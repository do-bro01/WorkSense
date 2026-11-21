"""학습용 데이터 증강. 이미지 대신 모델 입력 벡터(posture/model_input.py)를 바꾼다.

수업에서 배운 데이터 증강(뒤집기·회전·잘라내기)은 이미지를 조금씩 바꿔 같은 정답을 여러 모양으로 보여 준다.
여기서는 사진이 아니라 MediaPipe 점 좌표를 입력으로 쓰므로 같은 생각을 좌표에 적용한다.

- rotate: 머리·카메라가 화면 안에서 조금 기울어진 경우. 점과 어깨 위치를 돌리고 roll·어깨 기울기를 함께 바꾼다
- jitter_baseline: 사용자가 기준 자세를 매번 조금 다르게 등록하는 경우. 기준 대비 비율·각도를 흔든다
- jitter_points: MediaPipe 점이 프레임마다 조금씩 떨리는 경우

학습할 때만 쓴다. 실행(posture/classifier.py)은 원래 입력을 그대로 넣는다.
"""

from dataclasses import dataclass

import numpy as np

from posture.model_input import ANGLE_SCALE, FACE_INPUT_LEN, FACE_POINTS, TILT_SCALE

N_PTS = len(FACE_POINTS)
_TAIL = N_PTS * 3  # 얼굴 특징값이 시작하는 칸: face_scale_ratio, head_top_ratio, pitch Δ, pitch, yaw, roll
_ROLL = _TAIL + 5
_NECK = FACE_INPUT_LEN  # 어깨 특징값: neck_ratio, shoulder_height_ratio, tilt Δ, 왼어깨 x·y, 오른어깨 x·y
_TILT = FACE_INPUT_LEN + 2
_SHOULDERS = FACE_INPUT_LEN + 3
# 화면에서 θ 돌렸을 때 roll·어깨 기울기가 바뀌는 방향. 수집 데이터에서 잼 (눈 선 각도와 roll 상관 -0.97, 어깨 선과 기울기 0.80)
ROLL_SIGN = -1.0
TILT_SIGN = 1.0


@dataclass(frozen=True)
class AugmentConfig:
    rotate_deg: float = 0.0  # 회전 각도 범위 ±
    ratio_sd: float = 0.0  # 기준 대비 비율에 곱할 값의 표준편차 (1 ± sd)
    pitch_sd: float = 0.0  # 고개 각도 차이에 더할 값의 표준편차 (도)
    point_sd: float = 0.0  # 점 좌표에 더할 잡음의 표준편차 (얼굴 폭 단위)

    @property
    def enabled(self) -> bool:
        return any(v > 0 for v in (self.rotate_deg, self.ratio_sd, self.pitch_sd, self.point_sd))

    @property
    def name(self) -> str:
        parts = []
        if self.rotate_deg:
            parts.append(f"회전 ±{self.rotate_deg:g}°")
        if self.ratio_sd or self.pitch_sd:
            parts.append(f"기준 흔들기 {self.ratio_sd:g}·{self.pitch_sd:g}°")
        if self.point_sd:
            parts.append(f"점 잡음 {self.point_sd:g}")
        return ", ".join(parts) or "없음"


def _has_shoulder(x: np.ndarray) -> bool:
    return x.shape[1] > FACE_INPUT_LEN


def rotate(x: np.ndarray, deg: np.ndarray) -> np.ndarray:
    """(n, d) 입력의 점을 얼굴 중심(원점) 기준으로 화면에서 deg도 돌린다."""
    out = x.copy()
    t = np.radians(deg)[:, None]
    c, s = np.cos(t), np.sin(t)
    pts = out[:, :_TAIL].reshape(len(x), N_PTS, 3)
    px, py = pts[:, :, 0].copy(), pts[:, :, 1].copy()
    pts[:, :, 0] = px * c - py * s
    pts[:, :, 1] = px * s + py * c
    out[:, :_TAIL] = pts.reshape(len(x), -1)
    out[:, _ROLL] += ROLL_SIGN * deg / ANGLE_SCALE
    if _has_shoulder(x):
        sh = out[:, _SHOULDERS : _SHOULDERS + 4].reshape(len(x), 2, 2)
        sx, sy = sh[:, :, 0].copy(), sh[:, :, 1].copy()
        sh[:, :, 0] = sx * c - sy * s
        sh[:, :, 1] = sx * s + sy * c
        out[:, _SHOULDERS : _SHOULDERS + 4] = sh.reshape(len(x), 4)
        out[:, _TILT] += TILT_SIGN * deg / TILT_SCALE
    return out


def jitter_baseline(x: np.ndarray, factors: np.ndarray, pitch_deg: np.ndarray) -> np.ndarray:
    """factors (n, 4): face_scale, head_top, neck, shoulder_height 비율에 곱할 값. pitch_deg (n,): 고개 각도 차이에 더할 값."""
    out = x.copy()
    out[:, _TAIL] *= factors[:, 0]
    out[:, _TAIL + 1] *= factors[:, 1]
    out[:, _TAIL + 2] += pitch_deg / ANGLE_SCALE
    if _has_shoulder(x):
        out[:, _NECK] *= factors[:, 2]
        out[:, _NECK + 1] *= factors[:, 3]
    return out


def jitter_points(x: np.ndarray, noise: np.ndarray) -> np.ndarray:
    """noise (n, 점 수, 3)를 점 좌표에 더한다."""
    out = x.copy()
    out[:, :_TAIL] += noise.reshape(len(x), -1)
    return out


def augment_batch(x: np.ndarray, rng: np.random.Generator, cfg: AugmentConfig) -> np.ndarray:
    """배치 하나에 설정한 증강을 모두 건다. 입력은 바꾸지 않는다."""
    if not cfg.enabled:
        return x
    out = np.asarray(x, dtype=np.float32)
    n = len(out)
    if cfg.rotate_deg:
        out = rotate(out, rng.uniform(-cfg.rotate_deg, cfg.rotate_deg, n).astype(np.float32))
    if cfg.ratio_sd or cfg.pitch_sd:
        factors = rng.normal(1.0, cfg.ratio_sd, (n, 4)).astype(np.float32) if cfg.ratio_sd else np.ones((n, 4), np.float32)
        pitch = rng.normal(0.0, cfg.pitch_sd, n).astype(np.float32) if cfg.pitch_sd else np.zeros(n, np.float32)
        out = jitter_baseline(out, factors, pitch)
    if cfg.point_sd:
        out = jitter_points(out, rng.normal(0.0, cfg.point_sd, (n, N_PTS, 3)).astype(np.float32))
    return out.astype(np.float32, copy=False)
