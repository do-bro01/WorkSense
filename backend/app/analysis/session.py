"""작업 세션 판정.

자세 샘플만으로 사람이 자리에 있는지 판단한다.
- 사람이 감지되면 세션을 시작한다. 회의·일시정지·카메라 없음은 자리에 있는 것으로 본다.
- 사람 없음이 break_after_sec보다 짧으면 작업 시간에 포함하고, 길면 휴식으로 센다.
- 사람 없음이 end_after_sec 이상이면 세션을 끝낸다. 샘플이 끊긴 시간도 자리 비움으로 본다.

모든 계산은 captured_at과 인자로 받은 시각으로만 한다.
"""

from dataclasses import dataclass
from datetime import datetime

from backend.app.schemas import PauseReason, PostureSampleIn, PostureStatus


@dataclass(frozen=True)
class SessionRule:
    break_after_sec: float
    end_after_sec: float
    max_gap_sec: float  # 샘플 사이가 이보다 벌어지면 그 사이를 자리 비움으로 본다


@dataclass
class ActiveSession:
    started_at: datetime
    last_present_at: datetime
    sitting_since: datetime  # 마지막 휴식이 끝난 시각 (없으면 세션 시작)
    break_count: int = 0
    break_seconds: float = 0.0
    absent_since: datetime | None = None
    warning_seconds: float = 0.0
    bad_seconds: float = 0.0
    bad_sample_seconds: float = 0.0


@dataclass(frozen=True)
class FinishedSession:
    started_at: datetime
    ended_at: datetime
    work_minutes: float
    break_count: int
    warning_posture_minutes: float
    bad_posture_minutes: float
    bad_sample_minutes: float


@dataclass(frozen=True)
class SessionSnapshot:
    active: bool
    started_at: datetime | None = None
    work_minutes: float = 0.0
    sitting_minutes: float = 0.0
    on_break: bool = False
    break_count: int = 0
    warning_posture_minutes: float = 0.0
    bad_posture_minutes: float = 0.0
    bad_sample_minutes: float = 0.0


def _is_present(sample: PostureSampleIn) -> bool:
    """자리에 있는가. 회의·사용자 일시정지는 있는 것으로 보고, 화면 잠금과 휴식 버튼은 자리를 떠난 것으로 본다."""
    if sample.status is PostureStatus.no_person:
        return False
    if sample.status is PostureStatus.paused and sample.pause_reason in (PauseReason.screen_locked, PauseReason.break_):
        return False
    return True


def _min(seconds: float) -> float:
    return round(max(seconds, 0.0) / 60, 1)


class SessionTracker:
    def __init__(self, rule: SessionRule):
        self.rule = rule
        self.active: ActiveSession | None = None
        self.last_at: datetime | None = None
        self._last_state: str | None = None  # 직전 샘플의 자세 상태 (자리에 없었으면 None)
        self._last_bad: bool | None = None

    def update(self, sample: PostureSampleIn, posture_state: str, is_bad: bool | None) -> FinishedSession | None:
        """샘플 하나를 반영한다. 이 샘플로 세션이 끝났으면 끝난 세션을 돌려준다."""
        at = sample.captured_at
        if self.last_at is not None and at <= self.last_at:
            return None
        gap = (at - self.last_at).total_seconds() if self.last_at else None
        present = _is_present(sample)
        finished = None
        s = self.active

        if s is not None and gap is not None and gap > self.rule.max_gap_sec and s.absent_since is None:
            s.absent_since = self.last_at  # 샘플이 끊긴 시간: 마지막 샘플부터 자리 비움
        if s is not None and s.absent_since is not None:
            if (at - s.absent_since).total_seconds() >= self.rule.end_after_sec:
                finished = self._finish()
                s = None

        if s is not None and gap is not None and gap <= self.rule.max_gap_sec:
            if self._last_state == "warning":
                s.warning_seconds += gap
            elif self._last_state == "bad":
                s.bad_seconds += gap
            if self._last_bad:
                s.bad_sample_seconds += gap

        if present:
            if s is None:
                self.active = ActiveSession(started_at=at, last_present_at=at, sitting_since=at)
            else:
                if s.absent_since is not None:
                    away = (at - s.absent_since).total_seconds()
                    if away >= self.rule.break_after_sec:
                        s.break_count += 1
                        s.break_seconds += away
                        s.sitting_since = at
                    s.absent_since = None
                s.last_present_at = at
        elif s is not None and s.absent_since is None:
            s.absent_since = at

        self.last_at = at
        self._last_state = posture_state if present else None
        self._last_bad = is_bad if present else None
        return finished

    def close_if_idle(self, now: datetime) -> FinishedSession | None:
        """샘플이 오지 않은 채 end_after_sec가 지났으면 세션을 끝낸다."""
        s = self.active
        if s is None:
            return None
        start = s.absent_since or self.last_at
        if (now - start).total_seconds() >= self.rule.end_after_sec:
            return self._finish()
        return None

    def view(self, now: datetime) -> SessionSnapshot:
        s = self.active
        if s is None:
            return SessionSnapshot(active=False)
        absence_start = s.absent_since
        if absence_start is None and (now - self.last_at).total_seconds() > self.rule.max_gap_sec:
            absence_start = self.last_at
        on_break = absence_start is not None and (now - absence_start).total_seconds() >= self.rule.break_after_sec
        work_until = absence_start if on_break else self.last_at
        return SessionSnapshot(
            active=True,
            started_at=s.started_at,
            work_minutes=_min((work_until - s.started_at).total_seconds() - s.break_seconds),
            sitting_minutes=0.0 if on_break else _min((self.last_at - s.sitting_since).total_seconds()),
            on_break=on_break,
            break_count=s.break_count,
            warning_posture_minutes=_min(s.warning_seconds),
            bad_posture_minutes=_min(s.bad_seconds),
            bad_sample_minutes=_min(s.bad_sample_seconds),
        )

    def _finish(self) -> FinishedSession:
        s = self.active
        done = FinishedSession(
            started_at=s.started_at,
            ended_at=s.last_present_at,
            work_minutes=_min((s.last_present_at - s.started_at).total_seconds() - s.break_seconds),
            break_count=s.break_count,
            warning_posture_minutes=_min(s.warning_seconds),
            bad_posture_minutes=_min(s.bad_seconds),
            bad_sample_minutes=_min(s.bad_sample_seconds),
        )
        self.active = None
        self._last_state = None
        self._last_bad = None
        return done
