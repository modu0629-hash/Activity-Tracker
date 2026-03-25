# Activity Tracker

PC 활동을 자동 추적하고 웹 대시보드 + Telegram으로 확인하는 시스템.

## 기능

- **앱 사용량 추적** — 2초 간격으로 활성 창 감지, 사용 시간 기록
- **브라우저 히스토리 수집** — Chrome, Edge, Brave, Firefox 등 자동 감지
- **검색 기록 추출** — Google, Naver, YouTube, Bing, DuckDuckGo 등
- **로그인/로그아웃 세션 기록**
- **실시간 웹 대시보드** — Flask + SocketIO, 다크 테마, 모바일 반응형
- **Cloudflare Tunnel** — 외부에서 대시보드 접속 (cloudflared 자동 다운로드)
- **Telegram Bot** — 원격 PC 상태 확인 + PC 시작/종료 알림
- **비밀번호 인증** — 대시보드 접근 시 비밀번호 요구
- **Windows 자동 시작** — 레지스트리 등록

## 설치

```bash
pip install -r requirements.txt
```

## 실행

```bash
python main.py
```

첫 실행 시 비밀번호가 자동 생성되어 콘솔에 출력됩니다.

## 설정

`config.json`이 자동 생성됩니다. 주요 설정:

```json
{
  "telegram": {
    "bot_token": "YOUR_BOT_TOKEN",
    "enabled": true
  },
  "tunnel": {
    "enabled": true
  },
  "tracker": {
    "port": 5555
  }
}
```

### Telegram Bot 설정

1. @BotFather에서 `/newbot`으로 봇 생성
2. 받은 토큰을 `config.json`의 `telegram.bot_token`에 입력
3. `telegram.enabled`를 `true`로 변경
4. 봇에게 `/start` 전송하여 chat_id 자동 등록

### Telegram 명령어

| 명령어 | 설명 |
|--------|------|
| `/start` | Chat ID 등록 |
| `/status` | 현재 PC 상태 |
| `/apps` | 오늘 앱 사용량 TOP 10 |
| `/search` | 최근 검색 기록 |
| `/sessions` | 로그인/로그아웃 기록 |
| `/dashboard` | 대시보드 링크 |
| `/help` | 명령어 목록 |

### Windows 자동 시작

```bash
python install_startup.py install    # 등록
python install_startup.py uninstall  # 해제
python install_startup.py status     # 확인
```

## 기술 스택

- Python, Flask, Flask-SocketIO, eventlet
- SQLite
- pywin32, psutil
- python-telegram-bot
- cloudflared (자동 다운로드)
