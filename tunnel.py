"""
Cloudflare Tunnel — cloudflared를 이용한 외부 접속
계정 없이 Quick Tunnel 사용 (무료)
"""

import logging
import os
import platform
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

logger = logging.getLogger("activity_tracker.tunnel")

CLOUDFLARED_DIR = os.path.join(os.path.dirname(__file__), "bin")
CLOUDFLARED_EXE = os.path.join(CLOUDFLARED_DIR, "cloudflared.exe")
DOWNLOAD_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"

_tunnel_process = None
_tunnel_url = None


def is_installed():
    return os.path.isfile(CLOUDFLARED_EXE)


def download_cloudflared():
    """Download cloudflared.exe if not present."""
    if is_installed():
        logger.info("cloudflared already exists")
        return True

    os.makedirs(CLOUDFLARED_DIR, exist_ok=True)
    logger.info("Downloading cloudflared...")

    try:
        urllib.request.urlretrieve(DOWNLOAD_URL, CLOUDFLARED_EXE)
        logger.info(f"Downloaded to {CLOUDFLARED_EXE}")
        return True
    except Exception as e:
        logger.error(f"Failed to download cloudflared: {e}")
        return False


def start_tunnel(port=5555, on_url_ready=None):
    """Start cloudflared quick tunnel in background.

    Args:
        port: Local port to tunnel
        on_url_ready: Callback(url) when tunnel URL is available
    """
    global _tunnel_process, _tunnel_url

    if not download_cloudflared():
        logger.error("Cannot start tunnel: cloudflared not available")
        return

    def run():
        global _tunnel_process, _tunnel_url

        try:
            cmd = [CLOUDFLARED_EXE, "tunnel", "--url", f"http://localhost:{port}"]
            logger.info(f"Starting tunnel: {' '.join(cmd)}")

            _tunnel_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                encoding="utf-8",
                errors="replace",
            )

            # Parse output to find the tunnel URL
            url_notified = False
            for line in iter(_tunnel_process.stdout.readline, ""):
                line = line.strip()
                if line:
                    logger.debug(f"cloudflared: {line}")

                # Look for the trycloudflare.com URL (notify once only)
                if not url_notified:
                    match = re.search(r"(https://[a-zA-Z0-9\-]+\.trycloudflare\.com)", line)
                    if match:
                        _tunnel_url = match.group(1)
                        logger.info(f"Tunnel URL: {_tunnel_url}")
                        url_notified = True
                        if on_url_ready:
                            on_url_ready(_tunnel_url)

            _tunnel_process.wait()
            logger.info("Tunnel process exited")

        except Exception as e:
            logger.error(f"Tunnel error: {e}")

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def stop_tunnel():
    global _tunnel_process
    if _tunnel_process:
        try:
            _tunnel_process.terminate()
            _tunnel_process.wait(timeout=5)
        except Exception:
            try:
                _tunnel_process.kill()
            except Exception:
                pass
        _tunnel_process = None
        logger.info("Tunnel stopped")


def get_tunnel_url():
    return _tunnel_url
