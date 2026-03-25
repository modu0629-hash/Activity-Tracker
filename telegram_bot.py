"""
Telegram Bot — PC 상태 알림 + 원격 조회
Commands:
  /start    — Chat ID 자동 등록 (최초 1회만, 이미 설정되어 있으면 해당 ID만 허용)
  /상태     — 현재 PC 상태 (앱, 업타임)
  /앱       — 오늘 앱 사용량 TOP 10
  /검색     — 최근 검색 기록
  /세션     — 최근 로그인/로그아웃 기록
  /스크린   — 현재 화면 정보
"""

import asyncio
import logging
import threading
from datetime import datetime
from functools import wraps

from telegram import Bot, Update
from telegram.ext import Application, CommandHandler, ContextTypes

import db
from config import load_config, save_config

logger = logging.getLogger("activity_tracker.telegram")

# Global reference
_bot_app = None
_bot = None
_tracker_ref = None
_tunnel_url = None


def set_tracker_ref(tracker):
    global _tracker_ref
    _tracker_ref = tracker


def set_tunnel_url(url):
    global _tunnel_url
    _tunnel_url = url


def _get_dashboard_url(base_url=None):
    """토큰이 포함된 대시보드 URL 생성."""
    url = base_url or _tunnel_url
    if not url:
        return None
    config = load_config()
    token = config.get("dashboard", {}).get("auto_login_token", "")
    if token:
        return f"{url}?token={token}"
    return url


def _format_duration(seconds):
    if not seconds:
        return "-"
    h = seconds // 3600
    m = (seconds % 3600) // 60
    s = seconds % 60
    if h > 0:
        return f"{h}시간 {m}분"
    if m > 0:
        return f"{m}분 {s}초"
    return f"{s}초"


# === Authorization ===

def authorized_only(func):
    """Decorator: only allow the registered chat_id to use commands."""
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = str(update.effective_chat.id)
        config = load_config()
        registered = config["telegram"].get("chat_id", "")

        if registered and chat_id != registered:
            await update.message.reply_text("접근이 거부되었습니다.")
            logger.warning(f"Unauthorized access attempt from chat_id={chat_id}")
            return

        return await func(update, context)
    return wrapper


# === Command Handlers ===

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = str(update.effective_chat.id)
    config = load_config()
    registered = config["telegram"].get("chat_id", "")

    # If chat_id is already set, only that user can use /start
    if registered and chat_id != registered:
        await update.message.reply_text("접근이 거부되었습니다. 이미 다른 사용자가 등록되어 있습니다.")
        logger.warning(f"Unauthorized /start attempt from chat_id={chat_id}")
        return

    config["telegram"]["chat_id"] = chat_id
    save_config(config)

    await update.message.reply_text(
        f"등록 완료! Chat ID: {chat_id}\n\n"
        f"/help 로 명령어 목록 확인"
    )


@authorized_only
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    session = db.get_current_session()

    if not session:
        await update.message.reply_text("PC가 꺼져 있거나 트래커가 실행 중이 아닙니다.")
        return

    login_dt = datetime.fromisoformat(session["login_time"])
    uptime = int((datetime.now() - login_dt).total_seconds())

    app = "알 수 없음"
    title = ""
    if _tracker_ref:
        app = _tracker_ref.current_app or "알 수 없음"
        title = _tracker_ref.current_title or ""

    text = (
        f"PC 상태: 켜짐\n"
        f"사용 시간: {_format_duration(uptime)}\n"
        f"시작: {login_dt.strftime('%H:%M:%S')}\n"
        f"\n"
        f"현재 앱: {app}\n"
        f"창 제목: {title[:60]}"
    )
    await update.message.reply_text(text)


@authorized_only
async def cmd_apps(update: Update, context: ContextTypes.DEFAULT_TYPE):
    summary = db.get_app_summary(days=1)

    if not summary:
        await update.message.reply_text("오늘 앱 사용 기록이 없습니다.")
        return

    lines = ["오늘 앱 사용량 TOP 10\n"]
    for i, app in enumerate(summary[:10], 1):
        dur = _format_duration(app["total_seconds"])
        lines.append(f"{i}. {app['app_name']} — {dur}")

    await update.message.reply_text("\n".join(lines))


@authorized_only
async def cmd_searches(update: Update, context: ContextTypes.DEFAULT_TYPE):
    searches = db.get_searches(days=1)

    if not searches:
        await update.message.reply_text("오늘 검색 기록이 없습니다.")
        return

    lines = ["최근 검색 기록\n"]
    for s in searches[:15]:
        t = datetime.fromisoformat(s["timestamp"]).strftime("%H:%M")
        lines.append(f"[{t}] {s['browser']}: {s['query']}")

    await update.message.reply_text("\n".join(lines))


@authorized_only
async def cmd_sessions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sessions = db.get_sessions(days=7)

    if not sessions:
        await update.message.reply_text("세션 기록이 없습니다.")
        return

    lines = ["최근 세션 기록\n"]
    for s in sessions[:10]:
        login = datetime.fromisoformat(s["login_time"]).strftime("%m/%d %H:%M")
        if s["logout_time"]:
            logout = datetime.fromisoformat(s["logout_time"]).strftime("%H:%M")
            dur = _format_duration(s["duration_seconds"])
            lines.append(f"{login} ~ {logout} ({dur})")
        else:
            lines.append(f"{login} ~ 사용 중")

    await update.message.reply_text("\n".join(lines))


@authorized_only
async def cmd_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    config = load_config()
    port = config["tracker"]["port"]
    text = f"대시보드 접속\n\n로컬: http://localhost:{port}"

    if _tunnel_url:
        text += f"\n외부: {_get_dashboard_url()}"
    else:
        text += "\n\n(Cloudflare Tunnel이 아직 연결되지 않았습니다)"

    await update.message.reply_text(text)


@authorized_only
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "명령어 목록:\n\n"
        "/status — 현재 PC 상태\n"
        "/apps — 오늘 앱 사용량 TOP 10\n"
        "/search — 최근 검색 기록\n"
        "/sessions — 로그인/로그아웃 기록\n"
        "/dashboard — 대시보드 링크\n"
        "/help — 이 도움말"
    )


# === Notification Functions ===

async def _send_message(text):
    config = load_config()
    chat_id = config["telegram"].get("chat_id")
    token = config["telegram"].get("bot_token")

    if not chat_id or not token:
        return

    try:
        bot = Bot(token=token)
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception as e:
        logger.warning(f"Telegram send error: {e}")


def notify_pc_started():
    """PC 시작 알림"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    text = f"PC가 켜졌습니다!\n시간: {now}"
    if _tunnel_url:
        text += f"\n대시보드: {_get_dashboard_url()}"

    try:
        loop = asyncio.new_event_loop()
        loop.run_until_complete(_send_message(text))
        loop.close()
    except Exception as e:
        logger.warning(f"Start notification error: {e}")


def notify_pc_stopped():
    """PC 종료 알림"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    session = db.get_current_session()
    duration = ""
    if session and session.get("login_time"):
        login_dt = datetime.fromisoformat(session["login_time"])
        secs = int((datetime.now() - login_dt).total_seconds())
        duration = f"\n사용 시간: {_format_duration(secs)}"

    text = f"PC가 꺼집니다!\n시간: {now}{duration}"

    try:
        loop = asyncio.new_event_loop()
        loop.run_until_complete(_send_message(text))
        loop.close()
    except Exception as e:
        logger.warning(f"Stop notification error: {e}")


def notify_tunnel_url(url):
    """Tunnel URL 알림"""
    set_tunnel_url(url)
    dashboard_url = _get_dashboard_url(url)
    text = f"대시보드가 준비되었습니다!\n{dashboard_url}"
    try:
        loop = asyncio.new_event_loop()
        loop.run_until_complete(_send_message(text))
        loop.close()
    except Exception as e:
        logger.warning(f"Tunnel notification error: {e}")


# === Bot Runner ===

def start_bot():
    """Start Telegram bot in a background thread."""
    config = load_config()
    token = config["telegram"].get("bot_token")

    if not token:
        logger.info("Telegram bot token not set, skipping")
        return

    def run():
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            app = Application.builder().token(token).build()

            app.add_handler(CommandHandler("start", cmd_start))
            app.add_handler(CommandHandler("status", cmd_status))
            app.add_handler(CommandHandler("apps", cmd_apps))
            app.add_handler(CommandHandler("search", cmd_searches))
            app.add_handler(CommandHandler("sessions", cmd_sessions))
            app.add_handler(CommandHandler("dashboard", cmd_dashboard))
            app.add_handler(CommandHandler("help", cmd_help))

            logger.info("Telegram bot started")
            app.run_polling(drop_pending_updates=True)
        except Exception as e:
            logger.error(f"Telegram bot error: {e}")

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread
