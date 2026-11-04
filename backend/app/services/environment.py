"""센서 측정값을 받아 지표별 상태를 갱신한다."""

from datetime import datetime

from backend.app.analysis.environment import MetricRule, MetricTracker
from backend.app.config import METRICS
from backend.app.schemas import SensorReadingIn


class EnvironmentMonitor:
    def __init__(self, rules: dict[str, MetricRule], reset_after_sec: float | None = None):
        self.trackers = {metric: MetricTracker(rules[metric], reset_after_sec) for metric in METRICS}

    def update(self, received_at: datetime, reading: SensorReadingIn) -> None:
        for metric, tracker in self.trackers.items():
            tracker.update(received_at, getattr(reading, metric))

    def replay(self, history: list[tuple[datetime, SensorReadingIn]]) -> None:
        """서버를 다시 켰을 때 최근 기록으로 상태를 복원한다."""
        for received_at, reading in history:
            self.update(received_at, reading)

    def state(self, metric: str) -> str | None:
        return self.trackers[metric].state

    def since(self, metric: str) -> datetime | None:
        return self.trackers[metric].since

    def last_value_at(self, metric: str) -> datetime | None:
        return self.trackers[metric].last_value_at

    def smoothed(self, metric: str) -> float | None:
        """상태 판단에 쓰는 평활화(EMA) 값."""
        return self.trackers[metric].value
