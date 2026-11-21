"""학습용 데이터 증강 (posture/augment.py). 입력 벡터 모양은 posture/model_input.py를 따른다."""

import math

import pytest

np = pytest.importorskip("numpy")

from posture.augment import (  # noqa: E402
    AugmentConfig,
    augment_batch,
    jitter_baseline,
    jitter_points,
    rotate,
)
from posture.model_input import ANGLE_SCALE, FACE_INPUT_LEN, FACE_POINTS, SHOULDER_INPUT_LEN, TILT_SCALE  # noqa: E402

N_PTS = len(FACE_POINTS)
ROLL = N_PTS * 3 + 5
TILT = FACE_INPUT_LEN + 2


def sample(shoulder: bool = True, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.3, SHOULDER_INPUT_LEN if shoulder else FACE_INPUT_LEN).astype(np.float32)
    x[N_PTS * 3] = 1.2  # face_scale_ratio
    x[N_PTS * 3 + 1] = 0.9  # head_top_ratio
    if shoulder:
        x[FACE_INPUT_LEN] = 0.8  # neck_ratio
        x[FACE_INPUT_LEN + 1] = 1.05  # shoulder_height_ratio
    return x


def points(x: np.ndarray) -> np.ndarray:
    return x[: N_PTS * 3].reshape(N_PTS, 3)


def test_rotate_zero_is_identity():
    x = sample()
    np.testing.assert_allclose(rotate(x[None], np.zeros(1))[0], x, atol=1e-6)


def test_rotate_keeps_distances_and_z():
    x = sample()
    y = rotate(x[None], np.array([10.0]))[0]
    p, q = points(x), points(y)
    np.testing.assert_allclose(np.hypot(q[:, 0], q[:, 1]), np.hypot(p[:, 0], p[:, 1]), atol=1e-5)
    np.testing.assert_allclose(q[:, 2], p[:, 2], atol=1e-6)


def test_rotate_turns_eye_line_and_updates_roll_and_tilt():
    x = sample()
    y = rotate(x[None], np.array([8.0]))[0]
    a, b = FACE_POINTS.index(33), FACE_POINTS.index(263)

    def angle(v):
        p = points(v)
        return math.degrees(math.atan2(p[b, 1] - p[a, 1], p[b, 0] - p[a, 0]))

    assert angle(y) - angle(x) == pytest.approx(8.0, abs=1e-3)
    # 데이터에서 잰 관계: 화면에서 θ 돌리면 roll은 -θ, 어깨 기울기는 +θ
    assert (y[ROLL] - x[ROLL]) * ANGLE_SCALE == pytest.approx(-8.0, abs=1e-4)
    assert (y[TILT] - x[TILT]) * TILT_SCALE == pytest.approx(8.0, abs=1e-4)


def test_rotate_moves_shoulder_positions():
    x = sample()
    y = rotate(x[None], np.array([90.0]))[0]
    lx, ly = x[FACE_INPUT_LEN + 3], x[FACE_INPUT_LEN + 4]
    # 90도: (x, y) → (-y, x)
    assert y[FACE_INPUT_LEN + 3] == pytest.approx(-ly, abs=1e-5)
    assert y[FACE_INPUT_LEN + 4] == pytest.approx(lx, abs=1e-5)


def test_rotate_face_only_input():
    x = sample(shoulder=False)
    y = rotate(x[None], np.array([5.0]))[0]
    assert y.shape == x.shape
    assert (y[ROLL] - x[ROLL]) * ANGLE_SCALE == pytest.approx(-5.0, abs=1e-4)


def test_jitter_baseline_scales_ratios_and_shifts_pitch_only():
    x = sample()
    factors = np.array([[1.1, 0.9, 1.05, 0.95]])
    pitch = np.array([3.0])
    y = jitter_baseline(x[None], factors, pitch)[0]
    i = N_PTS * 3
    assert y[i] == pytest.approx(x[i] * 1.1)
    assert y[i + 1] == pytest.approx(x[i + 1] * 0.9)
    assert (y[i + 2] - x[i + 2]) * ANGLE_SCALE == pytest.approx(3.0, abs=1e-4)
    assert y[FACE_INPUT_LEN] == pytest.approx(x[FACE_INPUT_LEN] * 1.05)
    assert y[FACE_INPUT_LEN + 1] == pytest.approx(x[FACE_INPUT_LEN + 1] * 0.95)
    # 점 좌표와 절대 각도는 그대로
    np.testing.assert_array_equal(y[:i], x[:i])
    np.testing.assert_array_equal(y[i + 3 : i + 6], x[i + 3 : i + 6])


def test_jitter_points_touches_points_only():
    x = sample()
    y = jitter_points(x[None], np.full((1, N_PTS, 3), 0.01))[0]
    np.testing.assert_allclose(points(y) - points(x), 0.01, atol=1e-6)
    np.testing.assert_array_equal(y[N_PTS * 3 :], x[N_PTS * 3 :])


def test_augment_batch_off_returns_same_values():
    x = np.stack([sample(seed=s) for s in range(4)])
    y = augment_batch(x, np.random.default_rng(0), AugmentConfig())
    np.testing.assert_array_equal(y, x)


def test_augment_batch_is_reproducible_and_does_not_modify_input():
    x = np.stack([sample(seed=s) for s in range(8)])
    keep = x.copy()
    cfg = AugmentConfig(rotate_deg=8.0, ratio_sd=0.05, pitch_sd=3.0, point_sd=0.01)
    a = augment_batch(x, np.random.default_rng(1), cfg)
    b = augment_batch(x, np.random.default_rng(1), cfg)
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(x, keep)
    assert not np.allclose(a, x)
    assert a.dtype == np.float32


def test_augment_config_name():
    assert AugmentConfig().name == "없음"
    assert AugmentConfig(rotate_deg=8.0).enabled
