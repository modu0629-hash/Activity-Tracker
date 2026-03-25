import sqlite3
import os
from datetime import datetime, timedelta
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "activity.db")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                login_time TEXT NOT NULL,
                logout_time TEXT,
                duration_seconds INTEGER
            );

            CREATE TABLE IF NOT EXISTS app_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                app_name TEXT NOT NULL,
                window_title TEXT,
                start_time TEXT NOT NULL,
                end_time TEXT,
                duration_seconds INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                browser TEXT NOT NULL,
                query TEXT NOT NULL,
                url TEXT
            );

            CREATE TABLE IF NOT EXISTS browser_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                browser TEXT NOT NULL,
                url TEXT NOT NULL,
                title TEXT,
                UNIQUE(timestamp, browser, url)
            );
        """)


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# === Session ===

def start_session():
    now = datetime.now().isoformat()
    with get_conn() as conn:
        conn.execute("INSERT INTO sessions (login_time) VALUES (?)", (now,))
    return now


def end_session():
    now = datetime.now().isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, login_time FROM sessions WHERE logout_time IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row:
            login_dt = datetime.fromisoformat(row["login_time"])
            duration = int((datetime.now() - login_dt).total_seconds())
            conn.execute(
                "UPDATE sessions SET logout_time = ?, duration_seconds = ? WHERE id = ?",
                (now, duration, row["id"]),
            )


def get_sessions(days=7):
    since = (datetime.now() - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM sessions WHERE login_time >= ? ORDER BY login_time DESC", (since,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_current_session():
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE logout_time IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


# === App Usage ===

def save_app_usage(app_name, window_title, start_time, end_time, duration):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO app_usage (app_name, window_title, start_time, end_time, duration_seconds) VALUES (?, ?, ?, ?, ?)",
            (app_name, window_title, start_time, end_time, duration),
        )


def get_app_usage(days=1):
    since = (datetime.now() - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM app_usage WHERE start_time >= ? ORDER BY start_time DESC", (since,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_app_summary(days=1):
    since = (datetime.now() - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT app_name, SUM(duration_seconds) as total_seconds, COUNT(*) as count
               FROM app_usage WHERE start_time >= ?
               GROUP BY app_name ORDER BY total_seconds DESC""",
            (since,),
        ).fetchall()
    return [dict(r) for r in rows]


# === Searches ===

def save_search(timestamp, browser, query, url=None):
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM searches WHERE timestamp = ? AND browser = ? AND query = ?",
            (timestamp, browser, query),
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO searches (timestamp, browser, query, url) VALUES (?, ?, ?, ?)",
                (timestamp, browser, query, url),
            )


def get_searches(days=1):
    since = (datetime.now() - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM searches WHERE timestamp >= ? ORDER BY timestamp DESC", (since,)
        ).fetchall()
    return [dict(r) for r in rows]


# === Browser History ===

def save_browser_history(timestamp, browser, url, title):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO browser_history (timestamp, browser, url, title) VALUES (?, ?, ?, ?)",
            (timestamp, browser, url, title),
        )


def get_browser_history(days=1, limit=100):
    since = (datetime.now() - timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM browser_history WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT ?",
            (since, limit),
        ).fetchall()
    return [dict(r) for r in rows]
