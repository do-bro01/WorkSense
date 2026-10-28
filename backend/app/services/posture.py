"""자세 샘플을 받아 자세 상태를 갱신한다."""

from datetime import datetime

from backend.app.analysis.posture import PostureRule, PostureTracker
from backend.app.schemas import PostureSampleIn


class PostureMonitor:
    def __init__(self, rule: PostureRule, stale_sec: float):
        self.tracker = PostureTracker(rule)
        self.stale_sec = stale_sec

    def update(self, sample: PostureSampleIn) -> None:
        self.tracker.update(sample)

    def replay(self, history: list[PostureSampleIn]) -> None:
        """서버를 다시 켰을 때 최근 기록으로 상태를 복원한다."""
        for sample in history:
            self.update(sample)

    def is_stale(self, now: datetime) -> bool:
        last = self.tracker.last_at
        return last is None or (now - last).total_seconds() > self.stale_sec

    def state(self, now: datetime) -> str:
        return "unknown" if self.is_stale(now) else self.tracker.state

    def since(self, now: datetime) -> datetime | None:
        return None if self.is_stale(now) else self.tracker.since

    @property
    def bad_minutes(self) -> float:
        return round(self.tracker.bad_seconds / 60, 1)
