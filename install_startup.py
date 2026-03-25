"""
Windows 시작 시 Activity Tracker 자동 실행 등록/해제
"""

import os
import sys
import winreg

APP_NAME = "ActivityTracker"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MAIN_SCRIPT = os.path.join(SCRIPT_DIR, "main.py")
PYTHONW = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")

# pythonw가 없으면 python 사용
if not os.path.exists(PYTHONW):
    PYTHONW = sys.executable

COMMAND = f'"{PYTHONW}" "{MAIN_SCRIPT}"'


def install():
    """Register in Windows startup (current user)."""
    key = winreg.OpenKey(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_SET_VALUE,
    )
    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, COMMAND)
    winreg.CloseKey(key)
    print(f"[OK] 자동 시작 등록 완료!")
    print(f"  명령어: {COMMAND}")


def uninstall():
    """Remove from Windows startup."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        )
        winreg.DeleteValue(key, APP_NAME)
        winreg.CloseKey(key)
        print("[OK] 자동 시작 해제 완료!")
    except FileNotFoundError:
        print("[INFO] 자동 시작이 등록되어 있지 않습니다.")


def status():
    """Check if registered."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_READ,
        )
        value, _ = winreg.QueryValueEx(key, APP_NAME)
        winreg.CloseKey(key)
        print(f"[등록됨] {value}")
    except FileNotFoundError:
        print("[미등록] 자동 시작이 설정되어 있지 않습니다.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("사용법:")
        print("  python install_startup.py install   — 자동 시작 등록")
        print("  python install_startup.py uninstall — 자동 시작 해제")
        print("  python install_startup.py status    — 상태 확인")
        sys.exit(0)

    cmd = sys.argv[1].lower()
    if cmd == "install":
        install()
    elif cmd == "uninstall":
        uninstall()
    elif cmd == "status":
        status()
    else:
        print(f"알 수 없는 명령: {cmd}")
