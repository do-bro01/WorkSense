"""랜드마크 → 절대 특징값 (docs/specs/자세분석_프로세스.md 4장).

카메라와 MediaPipe 없이 테스트할 수 있게 순수 함수로 둔다. 좌표는 픽셀이고 화면 y는 위가 0이다.
정규화 좌표는 x와 y 축척이 달라서, 거리를 재기 전에 landmarks.py에서 픽셀로 바꿔 넘긴다.
"""

import math
from dataclasses import dataclass

MIN_VISIBILITY = 0.5  # 이보다 낮은 코·어깨가 있는 프레임은 쓰지 않는다
MIN_SHOULDER_PX = 1.0  # 어깨 폭이 이보다 작으면 비율을 계산할 수 없다

# MediaPipe 회전 행렬에서 구한 pitch의 부호. 숙이면 +가 되도록 M1 실험 결과에 맞춰 정한다.
PITCH_SIGN = 1.0


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    visibility: float = 1.0


@dataclass(frozen=True)
class Landmarks:
    """한 프레임에서 특징값 계산에 쓰는 점만 추린 것. 원본 랜드마크 전체는 들고 다니지 않는다."""

    nose: Point
    shoulder_a: Point  # 두 어깨. 어느 쪽이 왼쪽인지는 계산에서 화면 x로 다시 정한다
    shoulder_b: Point
    face_left: Point | None  # 얼굴 좌우 끝 (Face Landmarker 234, 454). 얼굴을 못 찾으면 None
    face_right: Point | None
    forehead: Point | None  # 이마 끝 (Face Landmarker 10). 정수리 대신 쓴다
    rotation: list[list[float]] | None  # 머리 회전 행렬 3x3
    image_height: int


@dataclass(frozen=True)
class AbsoluteFeatures:
    """기준값과 비교하기 전의 절대값. 서버로 보내는 비율·차이는 calibration 기준과 나눠서 만든다 (M2)."""

    face_scale: float  # 얼굴 폭 ÷ 어깨 폭
    neck: float  # (어깨 중점 y − 코 y) ÷ 어깨 폭
    head_pitch_deg: float | None  # 숙이면 + (PITCH_SIGN 확인 전에는 부호 미확정)
    shoulder_height: float  # 어깨 중점 y ÷ 이미지 높이. 커지면 어깨가 내려간 것
    shoulder_tilt_deg: float  # 화면에서 오른쪽 어깨가 더 낮으면 +
    head_top: float | None  # 이마 끝 y ÷ 이미지 높이. 커지면 머리가 내려간 것 (실험용, 아직 서버로 보내지 않음)


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def pitch_from_rotation(r: list[list[float]]) -> float:
    """x축 회전 각도(도). 머리를 위아래로 끄덕이는 방향이다."""
    return math.degrees(math.atan2(r[2][1], r[2][2])) * PITCH_SIGN


def compute_features(lm: Landmarks) -> AbsoluteFeatures | None:
    """쓸 수 없는 프레임(점이 흐릿함, 얼굴 없음, 어깨 겹침)이면 None."""
    if min(lm.nose.visibility, lm.shoulder_a.visibility, lm.shoulder_b.visibility) < MIN_VISIBILITY:
        return None
    if lm.face_left is None or lm.face_right is None:
        return None
    shoulder_width = _dist(lm.shoulder_a, lm.shoulder_b)
    if shoulder_width < MIN_SHOULDER_PX:
        return None

    left, right = sorted((lm.shoulder_a, lm.shoulder_b), key=lambda p: p.x)
    mid_y = (left.y + right.y) / 2
    return AbsoluteFeatures(
        face_scale=_dist(lm.face_left, lm.face_right) / shoulder_width,
        neck=(mid_y - lm.nose.y) / shoulder_width,
        head_pitch_deg=pitch_from_rotation(lm.rotation) if lm.rotation is not None else None,
        shoulder_height=mid_y / lm.image_height,
        shoulder_tilt_deg=math.degrees(math.atan2(right.y - left.y, right.x - left.x)),
        head_top=lm.forehead.y / lm.image_height if lm.forehead is not None else None,
    )
