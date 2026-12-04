"""모듈 간 데이터 형식 (초안 v0.2).

사람이 읽는 설명은 docs/데이터형식.md, 예시 JSON은 docs/examples/에 있다.
세 곳이 어긋나지 않도록 backend/tests/test_contract.py가 예시 JSON을 이 모델로 검증한다.
"""

from enum import Enum
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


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


class PostureClass(str, Enum):
    """자세 모델이 구별하는 자세 4가지. 나쁜 자세는 neck_forward다.
    v1.4 (2026-11-16): slouch(상체 숙이기)는 정면 카메라로 목 빼기와 구별되지 않아 neck_forward로 합쳤다."""

    good = "good"
    closer = "closer"
    neck_forward = "neck_forward"
    looking_down = "looking_down"


class PostureModel(str, Enum):
    face = "face"  # 얼굴 점만 (어깨가 안 보일 때)
    face_shoulder = "face_shoulder"


PROBS_SUM_TOLERANCE = 0.01


class PauseReason(str, Enum):
    meeting = "meeting"
    screen_locked = "screen_locked"
    user = "user"  # 예전 "일시정지" 버튼. 대시보드에서는 더 쓰지 않지만 API는 받는다
    camera_unavailable = "camera_unavailable"
    break_ = "break"  # 휴식 버튼 (이슈 #24). 자리 비움으로 센다


class PostureFeatures(_Strict):
    """calibration 기준값과 비교한 특징값.

    `_ratio`는 기준 대비 비율이라 1.0이 기준과 같고, `_delta_deg`는 기준과의 차이라 0이 기준과 같다.
    """

    # 얼굴만으로 계산하는 값 (필수). 노트북 카메라는 어깨가 화면 아래로 잘리는 경우가 많다
    face_scale_ratio: float = Field(gt=0, description="얼굴 폭 ÷ 화면 폭, 기준 대비 비율. 화면에 다가가면 커진다")
    head_top_ratio: float = Field(
        gt=0, description="이마 끝(Face 10번) y ÷ 화면 높이, 기준 대비 비율. 화면 y는 위가 0이라 커지면 머리가 내려간 것"
    )
    head_pitch_delta_deg: float = Field(description="고개 숙임 각도, 기준과의 차이(도). 숙이면 +")
    # 어깨가 보일 때만 보내는 값
    neck_ratio: float | None = Field(
        default=None, gt=0, description="코–어깨선 세로 거리 ÷ 어깨 폭, 기준 대비 비율. 머리가 어깨 쪽으로 내려오면 작아진다"
    )
    shoulder_height_ratio: float | None = Field(
        default=None, gt=0, description="화면 속 어깨선의 y좌표, 기준 대비 비율. 화면 y는 위가 0이라 커지면 어깨가 내려간 것"
    )
    shoulder_tilt_delta_deg: float | None = Field(
        default=None, description="어깨선 기울기, 기준과의 차이(도). 화면에서 오른쪽 어깨가 더 낮아지면 +"
    )


class PostureSampleIn(_Strict):
    """한 번 분석한 결과. GOOD/WARNING/BAD 같은 시간 기반 상태는 서버가 captured_at 시간 차이로 계산한다."""

    captured_at: AwareDatetime
    status: PostureStatus
    camera_mode: CameraMode
    features: PostureFeatures | None = None
    bad_prob: float | None = Field(default=None, ge=0, le=1)
    label: SampleLabel | None = None
    pause_reason: PauseReason | None = Field(default=None, description="status가 paused일 때만")
    calibration_id: int | None = Field(default=None, ge=1, description="특징값 계산에 쓴 기준값 번호")
    # 학습한 자세 모델의 결과 (데이터형식 v1.3). 모델이 없으면 보내지 않는다
    posture_class: PostureClass | None = Field(default=None, description="확률이 가장 높은 자세")
    class_probs: dict[PostureClass, float] | None = Field(default=None, description="자세 4가지 확률. 합은 1")
    model: PostureModel | None = Field(default=None, description="판정에 쓴 모델 (얼굴 / 얼굴+어깨)")

    @model_validator(mode="after")
    def _fields_match_status(self) -> Self:
        model_fields = (self.posture_class, self.class_probs, self.model)
        if self.status is PostureStatus.ok:
            if self.features is None:
                raise ValueError("status가 ok이면 features가 있어야 한다")
        elif any(v is not None for v in (self.features, self.bad_prob, self.label, *model_fields)):
            raise ValueError("status가 ok가 아니면 features, bad_prob, label, 모델 결과를 보내지 않는다")
        if self.class_probs is not None:
            if any(not 0 <= p <= 1 for p in self.class_probs.values()):
                raise ValueError("class_probs의 확률은 0~1이어야 한다")
            if abs(sum(self.class_probs.values()) - 1) > PROBS_SUM_TOLERANCE:
                raise ValueError("class_probs의 합은 1이어야 한다")
        if (self.status is PostureStatus.paused) != (self.pause_reason is not None):
            raise ValueError("pause_reason은 status가 paused일 때만, 반드시 함께 보낸다")
        return self


# ---------- 자세 분석 프로세스 → 서버: POST /api/calibration ----------


class CalibrationBaseline(_Strict):
    """바른 자세의 절대값. 이후 특징값은 이 값 대비 비율로 계산한다."""

    face_scale: float = Field(gt=0, description="얼굴 폭 ÷ 화면 폭")
    head_top: float = Field(gt=0, description="이마 끝 y ÷ 화면 높이")
    head_pitch_deg: float
    # 어깨가 보일 때만
    neck: float | None = Field(default=None, gt=0)
    shoulder_height: float | None = Field(default=None, gt=0)
    shoulder_tilt_deg: float | None = None


class CalibrationIn(_Strict):
    captured_at: AwareDatetime
    duration_sec: float = Field(gt=0)
    sample_count: int = Field(gt=0)
    baseline: CalibrationBaseline


class CalibrationOut(CalibrationIn):
    """서버가 붙인 번호. 자세 샘플의 calibration_id와 비교해 기준값이 바뀌었는지 안다."""

    id: int = Field(ge=1)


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
    looking_down = "looking_down"  # 학습한 자세 모델이 있을 때만


class EnvironmentView(_Strict):
    updated_at: AwareDatetime | None = None
    co2_ppm: int | None = None
    co2_state: Co2State | None = None
    temperature_c: float | None = None
    temperature_state: LevelState | None = None
    humidity_pct: float | None = None
    humidity_state: LevelState | None = None
    illuminance_lux: float | None = None
    light_state: LightState | None = None


class PostureView(_Strict):
    updated_at: AwareDatetime | None = None
    state: PostureState = PostureState.unknown
    since: AwareDatetime | None = Field(default=None, description="현재 상태가 된 시각")
    bad_minutes: float = Field(default=0, description="나쁜 자세로 보낸 누적 분")
    features: PostureFeatures | None = None
    # 학습한 자세 모델이 있을 때 (데이터형식 v1.3)
    kind: PostureClass | None = Field(default=None, description="마지막 샘플의 자세 종류")
    bad_kind: PostureClass | None = Field(default=None, description="이어지는 나쁜 자세의 종류 (지금은 목 빼기 하나)")
    looking_down_minutes: float = Field(default=0, description="아래 보기가 이어진 분")
    # 경고 단계까지 남은 시간을 보여 주려고 (2026-11-24)
    bad_streak_sec: float = Field(default=0, description="지금 이어지고 있는 나쁜 자세의 길이(초)")
    warning_after_sec: float | None = Field(default=None, description="나쁜 자세가 이만큼 이어지면 WARNING")
    bad_after_sec: float | None = Field(default=None, description="나쁜 자세가 이만큼 이어지면 BAD")
    class_probs: dict[PostureClass, float] | None = None
    model: PostureModel | None = None


class SessionView(_Strict):
    active: bool = False
    started_at: AwareDatetime | None = None
    work_minutes: float = Field(default=0, description="세션 작업 시간 (휴식 제외)")
    sitting_minutes: float = Field(default=0, description="마지막 휴식 이후 연속 착석 시간")
    on_break: bool = False
    break_count: int = 0
    warning_posture_minutes: float = 0
    bad_posture_minutes: float = 0
    avg_co2_ppm: float | None = None
    max_co2_ppm: int | None = None
    avg_temperature_c: float | None = None


class OutdoorView(_Strict):
    observed_at: AwareDatetime | None = None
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
    state: str | None = Field(default=None, description="그 지표의 상태 이름 (예: temperature의 high, light의 dark)")
    since_min: float = Field(ge=0)
    trend: Trend = Trend.steady


class Recommendation(_Strict):
    action: str = Field(examples=["take_break_and_ventilate"])
    message: str
    reasons: list[str] = []
    issued_at: AwareDatetime
    cooldown_until: AwareDatetime | None = None
    intervention_id: int | None = Field(default=None, description="개입 로그 번호. 반응 버튼(POST /api/interventions/{id}/response)에 쓴다")
    rule_id: str | None = Field(default=None, description="이 권고를 만든 규칙 (backend/config/context.yaml)")
    separate_messages: list[str] = Field(default=[], description="묶은 권고일 때, 따로 알렸다면 냈을 권고 문구들")


class NotifyMode(str, Enum):
    """알림 방식. 평가(PROJECT_GUIDE.md 11장)에서 두 방식을 번갈아 쓰며 알림 수와 회복 비율을 비교한다."""

    combined = "combined"  # 묶은 알림: 행동 하나 (기본)
    separate = "separate"  # 따로 알림: 문제마다 하나


class ModeView(_Strict):
    paused: bool = False
    pause_reason: PauseReason | None = None
    camera_mode: CameraMode | None = None
    controlled: bool = Field(default=False, description="대시보드·/api/control로 켠 일시정지면 true (다시 시작 버튼을 보인다)")
    paused_until: AwareDatetime | None = Field(default=None, description="회의 모드·일시정지가 자동으로 풀리는 시각")
    notify_mode: NotifyMode = NotifyMode.combined
    replay_speed: float | None = Field(default=None, description="기록 재생 중이면 서버 시계 배속, 실제 모드면 null")


class ConnectionView(_Strict):
    connected: bool = False
    last_seen: AwareDatetime | None = Field(default=None, description="마지막으로 데이터를 받은 시각")


class ConnectionsView(_Strict):
    sensor: ConnectionView = ConnectionView()
    camera: ConnectionView = ConnectionView()


class ContextOut(_Strict):
    generated_at: AwareDatetime
    environment: EnvironmentView
    posture: PostureView
    session: SessionView
    outdoor: OutdoorView | None = None
    issues: list[Issue] = []
    recommendation: Recommendation | None = None
    mode: ModeView = ModeView()
    connections: ConnectionsView = ConnectionsView()


# ---------- 서버 → 대시보드: GET /api/environment/history ----------


class EnvironmentPoint(_Strict):
    received_at: AwareDatetime
    co2_ppm: int | None = None
    temperature_c: float | None = None
    humidity_pct: float | None = None
    illuminance_lux: float | None = None



# ---------- 서버 → 대시보드: GET /api/sessions ----------


class SessionRecord(_Strict):
    id: int
    started_at: AwareDatetime
    ended_at: AwareDatetime
    work_minutes: float
    break_count: int
    warning_posture_minutes: float
    bad_posture_minutes: float
    bad_sample_minutes: float
    avg_co2_ppm: float | None = None
    max_co2_ppm: int | None = None
    avg_temperature_c: float | None = None



# ---------- 서버 → 대시보드: GET /api/interventions ----------


class InterventionOutcome(str, Enum):
    pending = "pending"
    followed = "followed"
    ignored = "ignored"


class NotifyModeIn(_Strict):
    mode: NotifyMode


class NotifyModeOut(_Strict):
    mode: NotifyMode
    changed_at: AwareDatetime | None = None


class InterventionFeedbackIn(_Strict):
    inappropriate: bool = Field(description="부적절한 알림이었다고 표시. false로 다시 보내면 표시를 지운다")


class UserResponse(str, Enum):
    done = "done"  # 했습니다
    snooze = "snooze"  # 10분 뒤에


class InterventionResponseIn(_Strict):
    response: UserResponse


class InterventionRecord(_Strict):
    id: int
    issued_at: AwareDatetime
    action: str
    rule_id: str
    message: str
    reasons: list[str] = []
    outcome: InterventionOutcome
    outcome_at: AwareDatetime | None = None
    notify_mode: NotifyMode = NotifyMode.combined
    inappropriate: bool = False
    user_response: UserResponse | None = Field(default=None, description="대시보드 반응 버튼 (자동 판단 outcome과 따로 남긴다)")
    user_response_at: AwareDatetime | None = None


class OutcomeCounts(_Strict):
    total: int = 0
    followed: int = 0
    ignored: int = 0
    pending: int = 0
    inappropriate: int = 0


class InterventionSummary(_Strict):
    """평가 계획(기획서 7.8)의 알림 수·반응률 측정에 쓴다."""

    since: AwareDatetime | None = None
    overall: OutcomeCounts
    by_action: dict[str, OutcomeCounts] = {}
    by_mode: dict[str, OutcomeCounts] = {}


# ---------- 대시보드·자세 분석 ↔ 서버: /api/control ----------


class ControlReason(str, Enum):
    """대시보드에서 켤 수 있는 일시정지 이유. 화면 잠금·카메라 사용 불가는 자세 분석 프로세스가 알린다."""

    meeting = "meeting"
    user = "user"
    break_ = "break"


class ControlIn(_Strict):
    paused: bool
    pause_reason: ControlReason | None = None

    @model_validator(mode="after")
    def _reason_matches_paused(self) -> Self:
        if self.paused and self.pause_reason is None:
            raise ValueError("paused가 true면 pause_reason이 필요하다")
        if not self.paused and self.pause_reason is not None:
            raise ValueError("paused가 false면 pause_reason을 보내지 않는다")
        return self


class ControlOut(_Strict):
    paused: bool = False
    pause_reason: ControlReason | None = None
    since: AwareDatetime | None = None
    until: AwareDatetime | None = Field(default=None, description="자동으로 풀리는 시각")
    screen_locked: bool = Field(default=False, description="화면이 잠겨 있다. 자세 분석은 카메라를 닫고 paused/screen_locked를 보낸다")
    camera_mode: CameraMode | None = Field(default=None, description="설정 화면에서 고른 카메라 모드. null이면 자세 분석의 기본값(OS별)")
    camera_interval_sec: int | None = Field(default=None, description="설정 화면에서 고른 가끔 켜기 간격(초)")


# ---------- 대시보드 ↔ 서버: /api/settings (설계 2026-11-13 6.9) ----------


class SettingsIn(_Strict):
    """설정 화면. 정해진 값만 받는다."""

    posture_warning_after_sec: Literal[10, 30, 60, 120] = Field(default=10, description="나쁜 자세가 이만큼 이어지면 WARNING")
    looking_down_caution_min: Literal[10, 20, 30] = Field(default=20, description="아래 보기가 이만큼 이어지면 권고")
    camera_mode: CameraMode | None = Field(default=None, description="null이면 OS 기본값 (맥 계속 켜기, 윈도우 가끔 켜기)")
    camera_interval_sec: Literal[5, 10, 30] = Field(default=10, description="가끔 켜기 간격")


class SettingsOut(_Strict):
    """지금 쓰는 값. 설정 화면에서 바꾸지 않았으면 yaml 값이라 선택지 밖일 수 있다 (예: 45초)."""

    posture_warning_after_sec: float
    looking_down_caution_min: float
    camera_mode: CameraMode | None = None
    camera_interval_sec: int = 10
    updated_at: AwareDatetime | None = None
