"""자세 모델 입력 만들기 (설계 4.4). 학습(posture/train.py)과 실행(posture/classifier.py)이 같은 함수를 쓴다.

입력은 두 가지다.
- 얼굴 입력: 얼굴 점 41개(얼굴 중심 기준, 얼굴 폭으로 나눔) + 기준 대비 얼굴 특징값 3개 + 머리 각도 3개
- 얼굴+어깨 입력: 얼굴 입력 + 기준 대비 어깨 특징값 3개 + 두 어깨 위치 4개

입력 모양을 바꾸면 INPUT_VERSION을 올린다. 버전이 다른 모델 파일은 쓰지 않는다.
카메라와 MediaPipe 없이 테스트할 수 있게 순수 함수로 둔다.
"""

import math

import numpy as np

from posture.features import MIN_VISIBILITY, PITCH_SIGN, AbsoluteFeatures, Landmarks, Point, to_relative

INPUT_VERSION = 1
CLASSES = ("good", "closer", "neck_forward", "slouch", "looking_down")
BAD_CLASSES = ("neck_forward", "slouch")

# MediaPipe Face Landmarker 얼굴 윤곽(FACE_OVAL) 36점. 모델 입력이 바뀌지 않도록 번호를 고정해 둔다
FACE_OVAL = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
    152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)  # fmt: skip
# 코끝, 두 눈 바깥 끝, 두 입꼬리
FACE_EXTRA = (1, 33, 263, 61, 291)
FACE_POINTS = FACE_OVAL + FACE_EXTRA
FACE_EDGE_A, FACE_EDGE_B = 234, 454  # 얼굴 좌우 끝. 원점과 척도를 정한다

ANGLE_SCALE = 30.0  # 각도(도)를 이 값으로 나눠 다른 입력과 크기를 맞춘다
TILT_SCALE = 10.0
FACE_INPUT_LEN = len(FACE_POINTS) * 3 + 6
SHOULDER_INPUT_LEN = FACE_INPUT_LEN + 7


def head_angles(rotation: list[list[float]]) -> tuple[float, float, float]:
    """회전 행렬 → (pitch, yaw, roll) 도. pitch는 features.pitch_from_rotation과 같다 (숙이면 +)."""
    r = rotation
    pitch = math.degrees(math.atan2(r[2][1], r[2][2])) * PITCH_SIGN
    yaw = math.degrees(math.asin(max(-1.0, min(1.0, -r[2][0]))))
    roll = math.degrees(math.atan2(r[1][0], r[0][0]))
    return pitch, yaw, roll


def _face_frame(lm: Landmarks) -> tuple[np.ndarray, float, float, float] | None:
    """얼굴 점을 픽셀로 바꾸고 (점 배열, 원점 x, 원점 y, 얼굴 폭)을 돌려준다."""
    if lm.face_mesh is None or len(lm.face_mesh) <= max(FACE_POINTS):
        return None
    w, h = lm.image_width, lm.image_height
    pts = np.asarray(lm.face_mesh, dtype=np.float64)
    # 정규화 좌표는 x·y 축척이 달라서 픽셀로 바꾼다. z는 MediaPipe가 x와 같은 축척으로 준다
    px = np.stack([pts[:, 0] * w, pts[:, 1] * h, pts[:, 2] * w], axis=1)
    a, b = px[FACE_EDGE_A], px[FACE_EDGE_B]
    width = math.hypot(a[0] - b[0], a[1] - b[1])
    if width < 1.0:
        return None
    return px, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, width


def face_input(lm: Landmarks, current: AbsoluteFeatures, base: AbsoluteFeatures) -> np.ndarray | None:
    """얼굴 입력. 얼굴 점 원본이나 회전 행렬이 없으면 None."""
    frame = _face_frame(lm)
    if frame is None or lm.rotation is None:
        return None
    px, ox, oy, width = frame
    sel = px[list(FACE_POINTS)]
    points = np.stack([(sel[:, 0] - ox) / width, (sel[:, 1] - oy) / width, sel[:, 2] / width], axis=1).reshape(-1)
    rel = to_relative(current, base)
    tail = [
        rel["face_scale_ratio"],
        rel["head_top_ratio"],
        rel["head_pitch_delta_deg"] / ANGLE_SCALE,
        *(angle / ANGLE_SCALE for angle in head_angles(lm.rotation)),
    ]
    return np.concatenate([points, np.asarray(tail)]).astype(np.float32)


def _visible(p: Point | None) -> bool:
    return p is not None and p.visibility >= MIN_VISIBILITY


def shoulder_input(lm: Landmarks, current: AbsoluteFeatures, base: AbsoluteFeatures) -> np.ndarray | None:
    """얼굴+어깨 입력. 어깨가 안 보이거나 기준값에 어깨 값이 없으면 None."""
    face = face_input(lm, current, base)
    if face is None or not (_visible(lm.shoulder_a) and _visible(lm.shoulder_b)):
        return None
    rel = to_relative(current, base)
    keys = ("neck_ratio", "shoulder_height_ratio", "shoulder_tilt_delta_deg")
    if any(k not in rel for k in keys):
        return None
    _, ox, oy, width = _face_frame(lm)
    left, right = sorted((lm.shoulder_a, lm.shoulder_b), key=lambda p: p.x)
    tail = [
        rel["neck_ratio"],
        rel["shoulder_height_ratio"],
        rel["shoulder_tilt_delta_deg"] / TILT_SCALE,
        (left.x - ox) / width,
        (left.y - oy) / width,
        (right.x - ox) / width,
        (right.y - oy) / width,
    ]
    return np.concatenate([face, np.asarray(tail, dtype=np.float32)]).astype(np.float32)


def choose_input(lm: Landmarks, current: AbsoluteFeatures, base: AbsoluteFeatures) -> tuple[str, np.ndarray] | None:
    """어깨가 보이면 얼굴+어깨 모델, 아니면 얼굴 모델 입력. 얼굴 입력도 못 만들면 None."""
    x = shoulder_input(lm, current, base)
    if x is not None:
        return "face_shoulder", x
    x = face_input(lm, current, base)
    if x is not None:
        return "face", x
    return None
