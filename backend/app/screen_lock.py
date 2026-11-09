"""화면 잠금 감지 (PROJECT_GUIDE.md 7장 일시정지와 회의 모드).

OS별 방식은 이 모듈 안에만 둔다.
- 맥: `ioreg`의 IOConsoleUsers에 CGSSessionScreenIsLocked가 켜져 있으면 잠김 (기본 설치, 추가 패키지 없음)
- 윈도우: 잠금 화면에서는 입력 데스크톱을 열거나 바꿀 수 없다 (user32 OpenInputDesktop / SwitchDesktop)
- 그 밖: 알 수 없음

WORKSENSE_SCREEN_LOCK=1일 때만 켜진다. scripts/run.py가 실제·가짜 모드에서 켜고, 기록 재생과 테스트에서는 꺼져 있다.
"""

import logging
import os
import plistlib
import subprocess
import sys
import time
from collections.abc import Callable

log = logging.getLogger("worksense.screen_lock")

Checker = Callable[[], bool | None]  # True 잠김, False 안 잠김, None 알 수 없음

_LOCK_KEYS = ("CGSSessionScreenIsLocked", "kCGSSessionScreenIsLocked")


def parse_ioreg(raw: bytes) -> bool | None:
    """`ioreg -n Root -d1 -a` 출력 → 잠김 여부."""
    try:
        root = plistlib.loads(raw)
    except Exception:
        return None
    users = root.get("IOConsoleUsers") if isinstance(root, dict) else None
    if not users:
        return None
    return any(bool(u.get(k)) for u in users for k in _LOCK_KEYS)


def _check_macos() -> bool | None:
    out = subprocess.run(["/usr/sbin/ioreg", "-n", "Root", "-d1", "-a"], capture_output=True, timeout=3, check=True)
    return parse_ioreg(out.stdout)


def _check_windows() -> bool | None:
    import ctypes

    user32 = ctypes.windll.user32
    desktop_switchdesktop = 0x0100
    handle = user32.OpenInputDesktop(0, False, desktop_switchdesktop)
    if not handle:
        return True  # 잠금 화면(보안 데스크톱)이 떠 있으면 열 수 없다
    try:
        return not user32.SwitchDesktop(handle)
    finally:
        user32.CloseDesktop(handle)


def os_checker() -> Checker | None:
    if sys.platform == "darwin":
        return _check_macos
    if sys.platform == "win32":
        return _check_windows
    return None


class ScreenLockMonitor:
    """잠김 여부를 cache_sec마다 한 번만 확인한다. 데이터가 들어올 때마다 판단하므로 매번 확인하지 않는다."""

    def __init__(self, check: Checker, cache_sec: float = 5.0, monotonic: Callable[[], float] = time.monotonic):
        self.check = check
        self.cache_sec = cache_sec
        self.monotonic = monotonic
        self._value = False
        self._checked_at: float | None = None

    def locked(self) -> bool:
        now = self.monotonic()
        if self._checked_at is None or now - self._checked_at >= self.cache_sec:
            try:
                self._value = bool(self.check())  # 알 수 없으면 안 잠긴 것으로 본다
            except Exception as exc:  # 확인 실패가 판단을 멈추면 안 된다
                log.warning("화면 잠금 확인 실패: %s", exc)
                self._value = False
            self._checked_at = now
        return self._value


def monitor_from_env() -> ScreenLockMonitor | None:
    if os.environ.get("WORKSENSE_SCREEN_LOCK", "0").lower() not in ("1", "true", "on"):
        return None
    check = os_checker()
    return ScreenLockMonitor(check) if check else None
