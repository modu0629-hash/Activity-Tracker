"""
Activity Tracker — 컴퓨터 활동 자동 추적 + 실시간 웹 대시보드
- Windows 시작 시 자동 실행
- Telegram Bot으로 원격 상태 확인 + 알림
- Cloudflare Tunnel로 외부에서 대시보드 접속
"""

import atexit
import logging
import os
import signal
import socket
import sys
import threading
import time
from datetime import datetime

import db
import monitors
from config import load_config, save_config, setup_wizard, ensure_dashboard_secrets, CONFIG_PATH
from server import app, emit_realtime_update, init_app_security
import server as server_module

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger("activity_tracker")


class ActivityTracker:
    def __init__(self):
        self.running = False
        self.current_app = None
        self.current_title = None
        self._last_app = None
        self._last_title = None
        self._app_start_time = None
        self._browsers = {}
        self._last_browser_check = 0

    def start(self):
        self.running = True

        # Init DB
        db.init_db()

        # Start session
        session_time = db.start_session()
        logger.info(f"Session started: {session_time}")

        # Detect browsers
        self._refresh_browsers()

        # Start monitoring threads
        threads = [
            threading.Thread(target=self._monitor_apps, daemon=True),
            threading.Thread(target=self._monitor_browsers, daemon=True),
        ]
        for t in threads:
            t.start()

        logger.info("All monitors started")

    def stop(self):
        self.running = False
        self._flush_current_app()
        db.end_session()
        logger.info("Session ended, tracker stopped")

    def _refresh_browsers(self):
        try:
            self._browsers = monitors.detect_browsers()
            names = list(self._browsers.keys())
            logger.info(f"Detected browsers: {names}")
        except Exception as e:
            logger.warning(f"Browser detection error: {e}")

    def _monitor_apps(self):
        """Track active window every 2 seconds."""
        while self.running:
            try:
                app_name, title = monitors.get_active_window()
                self.current_app = app_name
                self.current_title = title

                if app_name != self._last_app or title != self._last_title:
                    # App changed — save previous
                    self._flush_current_app()
                    self._last_app = app_name
                    self._last_title = title
                    self._app_start_time = datetime.now()

                    # Emit real-time update
                    try:
                        emit_realtime_update({
                            "type": "app_change",
                            "app": app_name,
                            "title": title,
                            "time": datetime.now().isoformat(),
                        })
                    except Exception:
                        pass

            except Exception as e:
                logger.debug(f"App monitor error: {e}")

            time.sleep(2)

    def _flush_current_app(self):
        """Save current app usage to DB."""
        if self._last_app and self._app_start_time:
            end_time = datetime.now()
            duration = int((end_time - self._app_start_time).total_seconds())
            if duration >= 3:  # Ignore very short switches
                db.save_app_usage(
                    self._last_app,
                    self._last_title,
                    self._app_start_time.isoformat(),
                    end_time.isoformat(),
                    duration,
                )

    def _monitor_browsers(self):
        """Check browser history every 30 seconds."""
        while self.running:
            try:
                # Refresh browser list every 5 minutes
                now = time.time()
                if now - self._last_browser_check > 300:
                    self._refresh_browsers()
                    self._last_browser_check = now

                for browser_name, db_path in self._browsers.items():
                    try:
                        entries = monitors.read_browser_history(browser_name, db_path, since_minutes=2)
                        for entry in entries:
                            # Save to browser history
                            db.save_browser_history(
                                entry["timestamp"],
                                entry["browser"],
                                entry["url"],
                                entry["title"],
                            )
                            # Check if it's a search
                            query = monitors.extract_search_query(entry["url"])
                            if query:
                                db.save_search(
                                    entry["timestamp"],
                                    entry["browser"],
                                    query,
                                    entry["url"],
                                )
                                try:
                                    emit_realtime_update({
                                        "type": "search",
                                        "browser": entry["browser"],
                                        "query": query,
                                        "time": entry["timestamp"],
                                    })
                                except Exception:
                                    pass

                    except Exception as e:
                        logger.debug(f"Error reading {browser_name}: {e}")

            except Exception as e:
                logger.warning(f"Browser monitor error: {e}")

            time.sleep(30)


def get_local_ip():
    """Get this machine's local network IP."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    # Load or create config
    if not os.path.exists(CONFIG_PATH):
        # Check for --setup flag or first run
        if "--setup" in sys.argv:
            config = setup_wizard()
        else:
            # Auto-create default config
            config = load_config()
            save_config(config)
            logger.info("Default config created. Run with --setup for interactive setup")
    else:
        config = load_config()

    # Ensure dashboard secrets exist (password + secret_key)
    config = ensure_dashboard_secrets(config)

    # Initialize Flask security (secret key, CORS, SocketIO)
    socketio = init_app_security(config)

    port = config["tracker"]["port"]
    tracker = ActivityTracker()
    server_module.tracker_ref = tracker

    # Graceful shutdown
    def shutdown(*args):
        logger.info("Shutting down...")
        # Send Telegram notification
        if config["telegram"]["enabled"] and config["telegram"].get("notify_on_stop"):
            try:
                import telegram_bot
                telegram_bot.notify_pc_stopped()
            except Exception as e:
                logger.warning(f"Shutdown notification failed: {e}")

        # Stop tunnel
        try:
            import tunnel
            tunnel.stop_tunnel()
        except Exception:
            pass

        tracker.stop()
        sys.exit(0)

    atexit.register(lambda: tracker.stop() if tracker.running else None)
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Start tracker
    tracker.start()

    # Start Telegram bot
    if config["telegram"]["enabled"]:
        try:
            import telegram_bot
            telegram_bot.set_tracker_ref(tracker)
            telegram_bot.start_bot()
            logger.info("Telegram bot started")

            if config["telegram"].get("notify_on_start"):
                # Delay notification slightly so tunnel URL can be included
                def delayed_start_notify():
                    time.sleep(10)  # Wait for tunnel
                    telegram_bot.notify_pc_started()
                threading.Thread(target=delayed_start_notify, daemon=True).start()
        except ImportError:
            logger.warning("python-telegram-bot not installed. Run: pip install python-telegram-bot")
        except Exception as e:
            logger.warning(f"Telegram bot error: {e}")

    # Start Cloudflare Tunnel
    if config["tunnel"]["enabled"]:
        try:
            import tunnel
            import telegram_bot

            def on_tunnel_ready(url):
                logger.info(f"External URL: {url}")
                try:
                    telegram_bot.notify_tunnel_url(url)
                except Exception:
                    pass

            tunnel.start_tunnel(port=port, on_url_ready=on_tunnel_ready)
            logger.info("Cloudflare Tunnel starting...")
        except Exception as e:
            logger.warning(f"Tunnel error: {e}")

    local_ip = get_local_ip()
    logger.info("=" * 50)
    logger.info(f"  Activity Tracker Running!")
    logger.info(f"  PC:    http://localhost:{port}")
    logger.info(f"  Local: http://{local_ip}:{port}")
    logger.info(f"  Telegram: {'ON' if config['telegram']['enabled'] else 'OFF'}")
    logger.info(f"  Tunnel:   {'Starting...' if config['tunnel']['enabled'] else 'OFF'}")
    logger.info("=" * 50)

    # Start web server (blocking) — bind to localhost only; Tunnel handles external
    socketio.run(app, host="127.0.0.1", port=port, log_output=False)


if __name__ == "__main__":
    main()
