"""자세 샘플을 받아 자세 상태를 갱신한다."""

from dataclasses import replace
from datetime import datetime

from backend.app.analysis.posture import PostureRule, PostureTracker, is_bad_sample
from backend.app.schemas import PostureSampleIn


class PostureMonitor:
    def __init__(self, rule: PostureRule, stale_sec: float):
        self.tracker = PostureTracker(rule)
        self.stale_sec = stale_sec

    def update(self, sample: PostureSampleIn) -> tuple[str, bool | None]:
        """샘플을 반영하고 (갱신된 자세 상태, 이 샘플이 나쁜 자세인지)를 돌려준다."""
        self.tracker.update(sample)
        return self.tracker.state, is_bad_sample(sample, self.tracker.rule.classify)

    def apply_settings(self, warning_after_sec: float, looking_down_caution_min: float) -> None:
        """설정 화면 값으로 판정 기준을 바꾼다. 지금까지 센 시간은 그대로 두고 기준만 바꾼다."""
        rule = self.tracker.rule
        self.tracker.rule = replace(
            rule,
            warning_after_sec=warning_after_sec,
            looking_down=replace(rule.looking_down, caution_after_min=looking_down_caution_min),
        )

    def is_stale(self, now: datetime) -> bool:
        last = self.tracker.last_at
        return last is None or (now - last).total_seconds() > self.stale_sec

    def state(self, now: datetime) -> str:
        return "unknown" if self.is_stale(now) else self.tracker.state

    def since(self, now: datetime) -> datetime | None:
        return None if self.is_stale(now) else self.tracker.since

    def kind(self, now: datetime) -> str | None:
        """마지막 샘플의 자세 종류 (모델이 있을 때)."""
        return None if self.is_stale(now) else self.tracker.kind

    def bad_streak_sec(self, now: datetime) -> float:
        return 0.0 if self.is_stale(now) else round(self.tracker.bad_streak_sec, 1)

    def thresholds(self) -> tuple[float, float]:
        """(WARNING, BAD)이 되는 나쁜 자세 시간(초)."""
        return self.tracker.rule.warning_after_sec, self.tracker.bad_after_sec

    def bad_kind(self, now: datetime) -> str | None:
        """이어지는 나쁜 자세의 종류 (지금은 목 빼기 하나)."""
        return None if self.is_stale(now) else self.tracker.bad_kind

    def looking_down_minutes(self, now: datetime) -> float:
        return 0.0 if self.is_stale(now) else self.tracker.looking_down_minutes(now)
