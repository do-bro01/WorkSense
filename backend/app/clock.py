"""서버 시계. 기록을 배속 재생할 때는 시계를 빠르게 돌린다.

시계를 같이 빠르게 돌려야 지속시간·쿨다운 같은 판정 기준이 실제와 같은 비율로 동작한다.
데이터만 빨리 보내면 "2분 이어져야 한다"는 조건이 12초짜리 기록으로 채워진다.
"""

import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def scaled_clock(
    speed: float,
    start: datetime | None = None,
    monotonic: Callable[[], float] = time.monotonic,
) -> Callable[[], datetime]:
    """start(기본: 지금)부터 speed배 빠르게 가는 시계."""
    origin = start or utc_now()
    real_origin = monotonic()

    def now() -> datetime:
        return origin + timedelta(seconds=(monotonic() - real_origin) * speed)

    return now
