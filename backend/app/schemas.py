"""모듈 간 데이터 형식 (초안 v0.1).

사람이 읽는 설명은 docs/데이터형식.md, 예시 JSON은 docs/examples/에 있다.
세 곳이 어긋나지 않도록 backend/tests/test_contract.py가 예시 JSON을 이 모델로 검증한다.
"""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    # 오타가 난 키를 조용히 무시하지 않도록 정의되지 않은 필드는 거부한다.
    model_config = ConfigDict(extra="forbid")


# ---------- ESP32 → 서버: POST /api/sensors ----------


class SensorReadingIn(_Strict):
    """ESP32가 보내는 측정값. 시각은 서버 수신 시각을 쓰므로 보내지 않는다.

    센서가 예열 중이거나 읽기에 실패하면 해당 값은 null로 보낸다.
    """

    device_id: str = Field(min_length=1, examples=["esp32-01"])
    co2_ppm: int | None = Field(default=None, ge=0, le=10000)
    temperature_c: float | None = Field(default=None, ge=-40, le=85)
    humidity_pct: float | None = Field(default=None, ge=0, le=100)
    illuminance_lux: float | None = Field(default=None, ge=0, le=100000)
    uptime_ms: int | None = Field(default=None, ge=0)


# ---------- 자세 분석 프로세스 → 서버: POST /api/posture ----------


class PostureStatus(str, Enum):
    ok = "ok"
    no_person = "no_person"
    paused = "paused"
    camera_unavailable = "camera_unavailable"


class CameraMode(str, Enum):
    continuous = "continuous"
    interval = "interval"


class SampleLabel(str, Enum):
    good = "good"
    bad = "bad"


class PostureFeatures(_Strict):
    """calibration 기준값 대비 비율. 1.0이면 기준과 같다."""

    face_scale_ratio: float = Field(gt=0, description="얼굴 크기 ÷ 어깨 폭, 기준 대비")
    neck_ratio: float = Field(gt=0, description="코–어깨선 세로 거리 ÷ 어깨 폭, 기준 대비")
    head_pitch_delta_deg: float = Field(description="고개 숙임 각도, 기준 대비 차이(도)")
    shoulder_height_ratio: float | None = Field(default=None, gt=0, description="화면 속 어깨 높이, 기준 대비")


class PostureSampleIn(_Strict):
    """한 번 분석한 결과. GOOD/WARNING/BAD 같은 시간 기반 상태는 서버가 계산한다."""

    captured_at: datetime
    status: PostureStatus
    camera_mode: CameraMode
    features: PostureFeatures | None = None
    bad_prob: float | None = Field(default=None, ge=0, le=1)
    label: SampleLabel | None = None


# ---------- 자세 분석 프로세스 → 서버: POST /api/calibration ----------


class CalibrationBaseline(_Strict):
    """바른 자세의 절대값. 이후 특징값은 이 값 대비 비율로 계산한다."""

    face_scale: float = Field(gt=0)
    neck: float = Field(gt=0)
    head_pitch_deg: float
    shoulder_height: float | None = Field(default=None, gt=0)


class CalibrationIn(_Strict):
    captured_at: datetime
    duration_sec: float = Field(gt=0)
    sample_count: int = Field(gt=0)
    baseline: CalibrationBaseline


# ---------- 서버 → 대시보드: GET /api/context/current ----------


class Co2State(str, Enum):
    normal = "normal"
    caution = "caution"
    ventilate = "ventilate"


class LevelState(str, Enum):
    low = "low"
    ok = "ok"
    high = "high"


class LightState(str, Enum):
    dark = "dark"
    ok = "ok"
    bright = "bright"


class PostureState(str, Enum):
    good = "good"
    warning = "warning"
    bad = "bad"
    unknown = "unknown"


class Trend(str, Enum):
    improving = "improving"
    steady = "steady"
    worsening = "worsening"


class Severity(str, Enum):
    caution = "caution"
    warning = "warning"
    bad = "bad"


class IssueType(str, Enum):
    posture = "posture"
    co2 = "co2"
    temperature = "temperature"
    humidity = "humidity"
    light = "light"
    sitting = "sitting"


class PauseReason(str, Enum):
    meeting = "meeting"
    screen_locked = "screen_locked"
    user = "user"
    camera_unavailable = "camera_unavailable"


class EnvironmentView(_Strict):
    updated_at: datetime | None = None
    co2_ppm: int | None = None
    co2_state: Co2State | None = None
    temperature_c: float | None = None
    temperature_state: LevelState | None = None
    humidity_pct: float | None = None
    humidity_state: LevelState | None = None
    illuminance_lux: float | None = None
    light_state: LightState | None = None


class PostureView(_Strict):
    updated_at: datetime | None = None
    state: PostureState = PostureState.unknown
    bad_minutes: float = 0
    features: PostureFeatures | None = None


class SessionView(_Strict):
    active: bool = False
    started_at: datetime | None = None
    work_minutes: float = 0


class OutdoorView(_Strict):
    observed_at: datetime | None = None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    pm25: float | None = None
    pm10: float | None = None
    pm25_grade: str | None = None
    precipitation: bool | None = None
    stale: bool = True


class Issue(_Strict):
    type: IssueType
    severity: Severity
    since_min: float = Field(ge=0)
    trend: Trend = Trend.steady


class Recommendation(_Strict):
    action: str = Field(examples=["take_break_and_ventilate"])
    message: str
    reasons: list[str] = []
    issued_at: datetime
    cooldown_until: datetime | None = None


class ModeView(_Strict):
    paused: bool = False
    pause_reason: PauseReason | None = None
    camera_mode: CameraMode | None = None


class ContextOut(_Strict):
    generated_at: datetime
    environment: EnvironmentView
    posture: PostureView
    session: SessionView
    outdoor: OutdoorView | None = None
    issues: list[Issue] = []
    recommendation: Recommendation | None = None
    mode: ModeView = ModeView()
