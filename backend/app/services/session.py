"""작업 세션을 갱신하고, 끝난 세션을 저장한다."""

from datetime import datetime

from backend.app.analysis.session import SessionRule, SessionSnapshot, SessionTracker
from backend.app.database.db import Database
from backend.app.schemas import PostureSampleIn


class SessionMonitor:
    def __init__(self, rule: SessionRule, db: Database):
        self.tracker = SessionTracker(rule)
        self.db = db

    def update(self, sample: PostureSampleIn, posture_state: str, is_bad: bool | None) -> None:
        finished = self.tracker.update(sample, posture_state, is_bad)
        if finished:
            self.db.insert_session(finished)

    def close_if_idle(self, now: datetime) -> None:
        finished = self.tracker.close_if_idle(now)
        if finished:
            self.db.insert_session(finished)

    def view(self, now: datetime) -> tuple[SessionSnapshot, dict]:
        """현재 세션 상태와, 세션 동안의 센서 통계."""
        snap = self.tracker.view(now)
        stats = self.db.sensor_stats(snap.started_at, now) if snap.active else {}
        return snap, stats
