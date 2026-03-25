"""
설정 관리 — config.json에 저장
"""

import json
import os
import secrets

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")

DEFAULT_CONFIG = {
    "telegram": {
        "bot_token": "",
        "chat_id": "",
        "enabled": False,
        "notify_on_start": True,
        "notify_on_stop": True,
    },
    "tunnel": {
        "enabled": True,
        "port": 5555,
    },
    "tracker": {
        "port": 5555,
        "app_check_interval": 2,
        "browser_check_interval": 30,
        "browser_refresh_interval": 300,
        "min_app_duration": 3,
    },
    "dashboard": {
        "password": "",
        "secret_key": "",
    },
}


def ensure_dashboard_secrets(config):
    """dashboard.secret_key / password 가 비어있으면 자동 생성 후 저장."""
    changed = False
    if "dashboard" not in config:
        config["dashboard"] = {}

    if not config["dashboard"].get("secret_key"):
        config["dashboard"]["secret_key"] = secrets.token_hex(32)
        changed = True

    if not config["dashboard"].get("auto_login_token"):
        config["dashboard"]["auto_login_token"] = secrets.token_urlsafe(32)
        changed = True

    if not config["dashboard"].get("password"):
        raw_password = secrets.token_urlsafe(12)
        from werkzeug.security import generate_password_hash
        config["dashboard"]["password"] = generate_password_hash(raw_password)
        changed = True
        print("=" * 50)
        print(f"  Dashboard password (auto-generated): {raw_password}")
        print("  This will only be shown once!")
        print("=" * 50)

    if changed:
        save_config(config)

    return config


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
        # Merge with defaults (keep new keys)
        config = DEFAULT_CONFIG.copy()
        for section, values in saved.items():
            if section in config and isinstance(values, dict):
                config[section].update(values)
            else:
                config[section] = values
        return config
    return DEFAULT_CONFIG.copy()


def save_config(config):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def setup_wizard():
    """Interactive setup for first run."""
    config = load_config()

    print("=" * 50)
    print("  Activity Tracker 초기 설정")
    print("=" * 50)

    # Telegram
    print("\n[Telegram Bot 설정]")
    print("1. @BotFather에게 /newbot 명령으로 봇 생성")
    print("2. 받은 토큰을 입력")
    print("3. 봇에게 아무 메시지를 보낸 후 Chat ID 입력")
    print()

    token = input("Bot Token (건너뛰려면 Enter): ").strip()
    if token:
        config["telegram"]["bot_token"] = token
        chat_id = input("Chat ID (건너뛰려면 Enter): ").strip()
        if chat_id:
            config["telegram"]["chat_id"] = chat_id
            config["telegram"]["enabled"] = True
            print("  → Telegram 설정 완료!")
        else:
            print("  → Chat ID 없이 저장. 나중에 /start 명령으로 자동 등록 가능")
            config["telegram"]["enabled"] = True

    # Tunnel
    print("\n[Cloudflare Tunnel]")
    print("외부 접속용 공개 URL을 자동 생성합니다.")
    tunnel = input("Tunnel 사용? (Y/n): ").strip().lower()
    config["tunnel"]["enabled"] = tunnel != "n"

    save_config(config)
    print("\n설정 저장 완료! config.json에서 수정 가능")
    return config
