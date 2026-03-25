import os
import glob
import shutil
import sqlite3
import tempfile
import time
import re
import logging
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse, parse_qs

import psutil

logger = logging.getLogger("activity_tracker")

# ============================================================
# Browser Detection — auto-discovers installed browsers
# ============================================================

BROWSER_PATHS = {
    "Chrome": os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\User Data"),
    "Edge": os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\User Data"),
    "Brave": os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data"),
    "Opera": os.path.expandvars(r"%APPDATA%\Opera Software\Opera Stable"),
    "Opera GX": os.path.expandvars(r"%APPDATA%\Opera Software\Opera GX Stable"),
    "Vivaldi": os.path.expandvars(r"%LOCALAPPDATA%\Vivaldi\User Data"),
    "Firefox": os.path.expandvars(r"%APPDATA%\Mozilla\Firefox\Profiles"),
}

# Search engine query param patterns
SEARCH_PATTERNS = [
    (r"google\.\w+/search", "q"),
    (r"bing\.com/search", "q"),
    (r"search\.naver\.com", "query"),
    (r"search\.daum\.net", "q"),
    (r"duckduckgo\.com/", "q"),
    (r"yahoo\.com/search", "p"),
    (r"youtube\.com/results", "search_query"),
]


def detect_browsers():
    """Return dict of {browser_name: history_db_path} for installed browsers."""
    found = {}

    for name, base_path in BROWSER_PATHS.items():
        if name == "Firefox":
            # Firefox uses a different structure
            if os.path.isdir(base_path):
                profiles = glob.glob(os.path.join(base_path, "*", "places.sqlite"))
                for p in profiles:
                    profile_name = os.path.basename(os.path.dirname(p))
                    key = f"Firefox ({profile_name})" if len(profiles) > 1 else "Firefox"
                    found[key] = p
        elif name in ("Opera", "Opera GX"):
            history = os.path.join(base_path, "History")
            if os.path.isfile(history):
                found[name] = history
        else:
            # Chromium-based: check Default and numbered profiles
            for profile_dir in ["Default"] + [f"Profile {i}" for i in range(1, 10)]:
                history = os.path.join(base_path, profile_dir, "History")
                if os.path.isfile(history):
                    key = f"{name} ({profile_dir})" if profile_dir != "Default" else name
                    found[key] = history

    # Scan for any other Chromium-based browsers in LocalAppData
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        known_dirs = {"Google", "Microsoft", "BraveSoftware", "Vivaldi"}
        for item in os.listdir(local_app):
            if item in known_dirs:
                continue
            candidate = os.path.join(local_app, item)
            if not os.path.isdir(candidate):
                continue
            # Look for Chromium User Data pattern
            for root, dirs, files in os.walk(candidate):
                if "History" in files and "User Data" in root:
                    history = os.path.join(root, "History")
                    browser_name = item
                    if browser_name not in found:
                        found[browser_name] = history
                # Don't recurse too deep
                if root.count(os.sep) - candidate.count(os.sep) > 3:
                    break

    return found


def _copy_and_read_db(db_path):
    """Copy browser DB to temp file (browser locks it) and return connection."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    try:
        shutil.copy2(db_path, tmp.name)
        conn = sqlite3.connect(tmp.name)
        conn.row_factory = sqlite3.Row
        return conn, tmp.name
    except Exception:
        os.unlink(tmp.name)
        raise


def _chrome_time_to_datetime(chrome_ts):
    """Convert Chromium microseconds-since-1601 to datetime."""
    if not chrome_ts or chrome_ts < 0:
        return None
    CHROME_EPOCH_OFFSET = 11644473600  # seconds between 1601 and 1970
    try:
        unix_ts = chrome_ts / 1_000_000 - CHROME_EPOCH_OFFSET
        return datetime.fromtimestamp(unix_ts)
    except (OverflowError, OSError, ValueError):
        return None


def _firefox_time_to_datetime(firefox_ts):
    """Convert Firefox microseconds-since-epoch to datetime."""
    if not firefox_ts or firefox_ts < 0:
        return None
    try:
        return datetime.fromtimestamp(firefox_ts / 1_000_000)
    except (OverflowError, OSError):
        return None


def extract_search_query(url):
    """Extract search query from URL if it matches a known search engine."""
    for pattern, param in SEARCH_PATTERNS:
        if re.search(pattern, url):
            parsed = urlparse(url)
            qs = parse_qs(parsed.query)
            if param in qs:
                return qs[param][0]
    return None


def read_browser_history(browser_name, db_path, since_minutes=5):
    """Read recent history from a browser's History DB."""
    results = []
    is_firefox = "Firefox" in browser_name

    try:
        conn, tmp_path = _copy_and_read_db(db_path)
    except Exception as e:
        logger.warning(f"Cannot read {browser_name} history: {e}")
        return results

    try:
        if is_firefox:
            cutoff_us = int((datetime.now().timestamp() - since_minutes * 60) * 1_000_000)
            rows = conn.execute(
                "SELECT url, title, last_visit_date FROM moz_places "
                "WHERE last_visit_date > ? ORDER BY last_visit_date DESC LIMIT 200",
                (cutoff_us,),
            ).fetchall()
            for row in rows:
                dt = _firefox_time_to_datetime(row["last_visit_date"])
                if dt:
                    results.append({
                        "timestamp": dt.isoformat(),
                        "browser": browser_name,
                        "url": row["url"],
                        "title": row["title"] or "",
                    })
        else:
            # Chromium: microseconds since 1601-01-01 UTC
            # epoch_offset = seconds between 1601-01-01 and 1970-01-01
            CHROME_EPOCH_OFFSET = 11644473600
            cutoff_ts = datetime.now().timestamp() - since_minutes * 60
            cutoff_chrome = int((cutoff_ts + CHROME_EPOCH_OFFSET) * 1_000_000)

            rows = conn.execute(
                "SELECT url, title, last_visit_time FROM urls "
                "WHERE last_visit_time > ? ORDER BY last_visit_time DESC LIMIT 200",
                (cutoff_chrome,),
            ).fetchall()
            for row in rows:
                dt = _chrome_time_to_datetime(row["last_visit_time"])
                if dt:
                    results.append({
                        "timestamp": dt.isoformat(),
                        "browser": browser_name,
                        "url": row["url"],
                        "title": row["title"] or "",
                    })
    except Exception as e:
        logger.warning(f"Error reading {browser_name}: {e}")
    finally:
        conn.close()
        os.unlink(tmp_path)

    return results


# ============================================================
# Active Window Monitor
# ============================================================

def get_active_window():
    """Return (app_name, window_title) of the current foreground window."""
    try:
        import win32gui
        import win32process

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None, None

        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)

        try:
            proc = psutil.Process(pid)
            app_name = proc.name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            app_name = "Unknown"

        return app_name, title
    except Exception:
        return None, None


# ============================================================
# System Session Monitor
# ============================================================

def get_boot_time():
    """Get system boot time."""
    return datetime.fromtimestamp(psutil.boot_time())
