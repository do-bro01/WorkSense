"""랜드마크 → 절대 특징값 → 기준 대비 비율·차이 (docs/specs/자세분석_프로세스.md 4장, 데이터형식 v1.0).

카메라와 MediaPipe 없이 테스트할 수 있게 순수 함수로 둔다. 좌표는 픽셀이고 화면 y는 위가 0이다.
정규화 좌표는 x와 y 축척이 달라서, 거리를 재기 전에 landmarks.py에서 픽셀로 바꿔 넘긴다.

얼굴 값(face_scale, head_top, head_pitch_deg)이 기본이고, 어깨 값은 어깨가 보일 때만 있다.
노트북 카메라는 어깨가 화면 아래로 잘리는 경우가 많아서다 (M1 결과).
"""

import math
import statistics
from dataclasses import asdict, dataclass

MIN_VISIBILITY = 0.5  # 이보다 낮은 코·어깨는 안 보인 것으로 본다
MIN_SHOULDER_PX = 1.0  # 어깨 폭이 이보다 작으면 비율을 계산할 수 없다
MIN_SHOULDER_SHARE = 0.5  # calibration 중 어깨가 보인 프레임이 이 비율보다 적으면 기준값에 어깨 값을 넣지 않는다

# MediaPipe 회전 행렬에서 구한 pitch의 부호. M1에서 숙이면 +로 확인했다.
PITCH_SIGN = 1.0


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    visibility: float = 1.0


@dataclass(frozen=True)
class Landmarks:
    """한 프레임의 점. 특징값 계산에 쓰는 점은 픽셀 좌표로 추리고, 원본 점 좌표는 face_mesh·pose_points에 담는다."""

    face_left: Point | None  # 얼굴 좌우 끝 (Face Landmarker 234, 454). 얼굴을 못 찾으면 None
    face_right: Point | None
    forehead: Point | None  # 이마 끝 (Face Landmarker 10). 정수리 대신 쓴다
    rotation: list[list[float]] | None  # 머리 회전 행렬 3x3
    nose: Point | None  # Pose Landmarker. 몸을 못 찾으면 None
    shoulder_a: Point | None  # 두 어깨. 어느 쪽이 왼쪽인지는 계산에서 화면 x로 다시 정한다
    shoulder_b: Point | None
    image_width: int
    image_height: int
    # 원본 점 좌표 (정규화 0~1). 특징값 계산에는 쓰지 않고, 자세 모델 입력·라이브 뷰·데이터 수집에 쓴다
    face_mesh: tuple[tuple[float, float, float], ...] | None = None  # 얼굴 478점 (x, y, z)
    pose_points: tuple[tuple[float, float, float, float], ...] | None = None  # 몸 33점 (x, y, z, visibility)


@dataclass(frozen=True)
class AbsoluteFeatures:
    """기준값과 비교하기 전의 절대값. calibration 기준값도 같은 모양이다 (데이터형식.md 3번 baseline)."""

    face_scale: float  # 얼굴 폭 ÷ 화면 폭. 다가가면 커진다
    head_top: float  # 이마 끝 y ÷ 화면 높이. 커지면 머리가 내려간 것
    head_pitch_deg: float  # 숙이면 +
    neck: float | None = None  # (어깨 중점 y − 코 y) ÷ 어깨 폭
    shoulder_height: float | None = None  # 어깨 중점 y ÷ 화면 높이. 커지면 어깨가 내려간 것
    shoulder_tilt_deg: float | None = None  # 화면에서 오른쪽 어깨가 더 낮으면 +

    def as_baseline(self) -> dict:
        """POST /api/calibration의 baseline. 없는 어깨 값은 빼고 보낸다."""
        return {k: v for k, v in asdict(self).items() if v is not None}


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _visible(p: Point | None) -> bool:
    return p is not None and p.visibility >= MIN_VISIBILITY


def pitch_from_rotation(r: list[list[float]]) -> float:
    """x축 회전 각도(도). 머리를 위아래로 끄덕이는 방향이다."""
    return math.degrees(math.atan2(r[2][1], r[2][2])) * PITCH_SIGN


def compute_features(lm: Landmarks) -> AbsoluteFeatures | None:
    """얼굴 값을 못 구하면 쓸 수 없는 프레임이라 None. 어깨가 안 보이면 어깨 값만 None."""
    if lm.face_left is None or lm.face_right is None or lm.forehead is None or lm.rotation is None:
        return None

    neck = shoulder_height = shoulder_tilt = None
    if _visible(lm.shoulder_a) and _visible(lm.shoulder_b):
        shoulder_width = _dist(lm.shoulder_a, lm.shoulder_b)
        if shoulder_width >= MIN_SHOULDER_PX:
            left, right = sorted((lm.shoulder_a, lm.shoulder_b), key=lambda p: p.x)
            mid_y = (left.y + right.y) / 2
            shoulder_height = mid_y / lm.image_height
            shoulder_tilt = math.degrees(math.atan2(right.y - left.y, right.x - left.x))
            if _visible(lm.nose):
                neck = (mid_y - lm.nose.y) / shoulder_width

    return AbsoluteFeatures(
        face_scale=_dist(lm.face_left, lm.face_right) / lm.image_width,
        head_top=lm.forehead.y / lm.image_height,
        head_pitch_deg=pitch_from_rotation(lm.rotation),
        neck=neck,
        shoulder_height=shoulder_height,
        shoulder_tilt_deg=shoulder_tilt,
    )


def baseline_from(samples: list[AbsoluteFeatures]) -> AbsoluteFeatures:
    """바른 자세 기록의 중앙값. 잠깐 움직인 프레임 몇 개가 기준을 끌고 가지 않게 평균 대신 중앙값을 쓴다."""
    if not samples:
        raise ValueError("기준값을 계산할 프레임이 없다")

    def median(name: str) -> float | None:
        values = [getattr(s, name) for s in samples if getattr(s, name) is not None]
        if name in ("neck", "shoulder_height", "shoulder_tilt_deg") and len(values) < len(samples) * MIN_SHOULDER_SHARE:
            return None  # 어깨가 대부분 안 보였으면 기준이 불안정하다. 이후 어깨 값은 계속 빠진다
        return statistics.median(values) if values else None

    return AbsoluteFeatures(**{name: median(name) for name in AbsoluteFeatures.__dataclass_fields__})


def to_relative(current: AbsoluteFeatures, base: AbsoluteFeatures) -> dict:
    """POST /api/posture의 features. 비율은 1.0, 차이는 0이 기준과 같다. 어깨 값은 지금과 기준 모두 있을 때만."""
    rel = {
        "face_scale_ratio": current.face_scale / base.face_scale,
        "head_top_ratio": current.head_top / base.head_top,
        "head_pitch_delta_deg": current.head_pitch_deg - base.head_pitch_deg,
    }
    if current.neck is not None and base.neck is not None:
        rel["neck_ratio"] = current.neck / base.neck
    if current.shoulder_height is not None and base.shoulder_height is not None:
        rel["shoulder_height_ratio"] = current.shoulder_height / base.shoulder_height
    if current.shoulder_tilt_deg is not None and base.shoulder_tilt_deg is not None:
        rel["shoulder_tilt_delta_deg"] = current.shoulder_tilt_deg - base.shoulder_tilt_deg
    return {k: round(v, 4) for k, v in rel.items()}
