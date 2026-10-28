"""최근 수신값 보관소.

뼈대 단계의 임시 구현이다. 다음 단계에서 SQLite 저장으로 바꾼다.
"""

from dataclasses import dataclass, field
from datetime import datetime

from backend.app.schemas import CalibrationOut, PostureSampleIn, SensorReadingIn


@dataclass
class LatestStore:
    sensor: SensorReadingIn | None = None
    sensor_received_at: datetime | None = None
    posture: PostureSampleIn | None = None
    calibration: CalibrationOut | None = None
    counts: dict[str, int] = field(default_factory=lambda: {"sensor": 0, "posture": 0})

    def reset(self) -> None:
        self.__init__()


store = LatestStore()
