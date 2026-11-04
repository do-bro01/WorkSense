"""데스크톱 알림 (PROJECT_GUIDE.md 2장, 10장).

OS별 방식은 이 모듈 안에만 둔다.
- 맥: osascript (기본 설치, 추가 패키지 없음)
- 윈도우: desktop-notifier (윈도우에서만 설치되는 의존성)
- 그 밖: 로그만 남긴다

WORKSENSE_NOTIFY=1일 때만 켜진다. scripts/run.py가 실제·가짜 모드에서 켜고, 기록 재생과 테스트에서는 꺼져 있다.
"""

import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable

from backend.app.schemas import Recommendation

log = logging.getLogger("worksense.notify")

Sender = Callable[[str, str], None]
TITLE = "WorkSense"


def notification_text(rec: Recommendation) -> tuple[str, str]:
    """권고 → (제목, 본문). 본문은 행동 문구 한 줄과 이유 한 줄이다."""
    body = rec.message
    if rec.reasons:
        body += "\n" + " · ".join(rec.reasons)
    return TITLE, body


# 문구를 스크립트에 끼워 넣지 않고 인자로 넘긴다. 따옴표가 들어 있어도 깨지지 않는다.
_APPLESCRIPT = [
    "-e", "on run argv",
    "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
    "-e", "end run",
]


def _send_macos(title: str, body: str) -> None:
    subprocess.run(["osascript", *_APPLESCRIPT, title, body], check=True, capture_output=True, timeout=10)


def _send_windows(title: str, body: str) -> None:
    from desktop_notifier import DesktopNotifierSync

    DesktopNotifierSync(app_name=TITLE).send(title=title, message=body)


def _send_log(title: str, body: str) -> None:
    log.warning("[알림] %s: %s", title, body.replace("\n", " / "))


def os_sender() -> Sender:
    if sys.platform == "darwin":
        return _send_macos
    if sys.platform == "win32":
        return _send_windows
    return _send_log


def in_background(send: Sender) -> Callable[[str, str], threading.Thread]:
    """알림 때문에 서버 응답이 늦어지지 않도록 별도 스레드에서 보낸다. 실패해도 서버는 계속 돈다."""

    def run(title: str, body: str) -> threading.Thread:
        def job() -> None:
            try:
                send(title, body)
            except Exception as exc:  # 알림 실패가 권고 판단을 멈추면 안 된다
                log.warning("알림 전송 실패: %s", exc)

        thread = threading.Thread(target=job, name="worksense-notify", daemon=True)
        thread.start()
        return thread

    return run


def sender_from_env() -> Sender | None:
    if os.environ.get("WORKSENSE_NOTIFY", "0").lower() not in ("1", "true", "on"):
        return None
    return in_background(os_sender())
