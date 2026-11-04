"""환경 상태 판정 (PROJECT_GUIDE.md 6장).

원시값 → EMA 평활화 → 히스테리시스 → 지속시간 조건 → 상태

모든 함수와 클래스는 시각을 인자로 받는다. 현재 시각을 직접 읽지 않으므로 기록을 재생해 테스트할 수 있다.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Band:
    """상태 하나. `lower` 이상이면 이 상태에 들어간다. 가장 낮은 상태는 `lower`가 None이다."""

    name: str
    lower: float | None


@dataclass(frozen=True)
class MetricRule:
    bands: list[Band]  # lower가 낮은 순서
    hysteresis: float  # 현재 상태에서 내려가려면 경계보다 이만큼 더 내려가야 한다
    sustain_sec: float  # 새 상태가 이 시간 이상 이어져야 바뀐다
    ema_tau_sec: float  # EMA 시간 상수. 0이면 평활화하지 않는다

    def __post_init__(self) -> None:
        if not self.bands or self.bands[0].lower is not None:
            raise ValueError("첫 번째 상태의 lower는 None이어야 한다")
        lowers = [b.lower for b in self.bands[1:]]
        if any(lo is None for lo in lowers) or lowers != sorted(lowers):
            raise ValueError("상태는 lower가 낮은 순서로 적어야 한다")


def ema_step(prev: float | None, value: float, dt_sec: float, tau_sec: float) -> float:
    """시간 간격이 일정하지 않아도 쓸 수 있는 지수 이동평균."""
    if prev is None or tau_sec <= 0:
        return value
    alpha = 1 - math.exp(-max(dt_sec, 0) / tau_sec)
    return prev + alpha * (value - prev)


def level_with_hysteresis(rule: MetricRule, value: float, current: int | None) -> int:
    """히스테리시스를 적용한 상태 번호. 현재 상태 이하로 머무르는 경계는 hysteresis만큼 낮춰 본다."""
    level = 0
    for i, band in enumerate(rule.bands[1:], start=1):
        threshold = band.lower
        if current is not None and i <= current:
            threshold -= rule.hysteresis
        if value >= threshold:
            level = i
    return level


@dataclass
class MetricTracker:
    """지표 하나의 상태를 측정값이 들어올 때마다 갱신한다."""

    rule: MetricRule
    # 값이 이보다 오래 끊겼다가 다시 오면 처음부터 판정한다 (센서를 껐다 켰을 때 예전 상태를 끌고 오지 않게)
    reset_after_sec: float | None = None
    value: float | None = None  # 평활화한 값
    state: str | None = None
    since: datetime | None = None  # 현재 상태가 된 시각
    last_value_at: datetime | None = None  # 마지막으로 값(null 아님)이 들어온 시각
    _candidate: int | None = field(default=None, repr=False)
    _candidate_since: datetime | None = field(default=None, repr=False)

    def _index(self) -> int | None:
        if self.state is None:
            return None
        return [b.name for b in self.rule.bands].index(self.state)

    def update(self, at: datetime, raw: float | None) -> None:
        if raw is None:
            return  # 센서 예열 중이거나 읽기 실패
        if (
            self.reset_after_sec is not None
            and self.last_value_at is not None
            and (at - self.last_value_at).total_seconds() > self.reset_after_sec
        ):
            self.value, self.state, self.since, self.last_value_at = None, None, None, None
            self._candidate, self._candidate_since = None, None
        dt = (at - self.last_value_at).total_seconds() if self.last_value_at else 0.0
        self.value = ema_step(self.value, raw, dt, self.rule.ema_tau_sec)
        self.last_value_at = at

        current = self._index()
        level = level_with_hysteresis(self.rule, self.value, current)

        if current is None:
            self._set(level, at)
            return
        if level == current:
            self._candidate = None
            return
        if self._candidate != level:
            self._candidate = level
            self._candidate_since = at
        if (at - self._candidate_since).total_seconds() >= self.rule.sustain_sec:
            self._set(level, at)

    def _set(self, level: int, at: datetime) -> None:
        self.state = self.rule.bands[level].name
        self.since = at
        self._candidate = None
        self._candidate_since = None
