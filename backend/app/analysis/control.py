"""회의 모드·사용자 일시정지 (PROJECT_GUIDE.md 7장).

대시보드 버튼이나 POST /api/control로 켜고 끈다. 켜져 있으면 서버가 바로 권고와 알림을 보류하고,
자세 분석 프로세스는 GET /api/control을 읽어 카메라를 닫는다.
켠 채 잊어도 하루 종일 멈추지 않도록 auto_resume_min 뒤에 자동으로 풀린다.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ControlState:
    paused: bool = False
    reason: str | None = None  # "meeting" | "user" | "break"
    since: datetime | None = None
    until: datetime | None = None  # 이 시각에 자동으로 풀린다. None이면 자동 해제 없음


class Control:
    def __init__(self, auto_resume_min: float):
        self.auto_resume = timedelta(minutes=auto_resume_min) if auto_resume_min > 0 else None
        self._state = ControlState()

    def set(self, now: datetime, paused: bool, reason: str | None = None) -> ControlState:
        if paused:
            until = now + self.auto_resume if self.auto_resume else None
            self._state = ControlState(paused=True, reason=reason, since=now, until=until)
        else:
            self._state = ControlState()
        return self._state

    def state(self, now: datetime) -> ControlState:
        s = self._state
        if s.paused and s.until is not None and now >= s.until:
            self._state = ControlState()
        return self._state
