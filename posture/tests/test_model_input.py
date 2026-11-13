"""자세 모델 입력 (설계 4.4). 학습과 실행이 같은 함수를 쓴다."""

import math

import pytest

np = pytest.importorskip("numpy")

from posture.features import AbsoluteFeatures, Point, compute_features, to_relative  # noqa: E402
from posture.model_input import (  # noqa: E402
    FACE_INPUT_LEN,
    FACE_POINTS,
    SHOULDER_INPUT_LEN,
    choose_input,
    face_input,
    head_angles,
    shoulder_input,
)
from posture.tests.test_features import IMAGE_H, IMAGE_W, rotation_x, upright  # noqa: E402


def mesh(cx: float = 0.5, cy: float = 0.45, width: float = 0.1, scale: float = 1.0) -> tuple:
    """478점을 원 위에 놓고, 234·454를 좌우 끝(폭 width)으로 둔다. 정규화 좌표."""
    r = width / 2 * scale
    pts = []
    for i in range(478):
        a = 2 * math.pi * i / 478
        pts.append((cx + r * math.cos(a) * 0.8, cy + r * math.sin(a), 0.01 * scale * math.sin(3 * a)))
    pts[234] = (cx - r, cy, 0.0)
    pts[454] = (cx + r, cy, 0.0)
    return tuple(pts)


def lm_with(face=None, **kw):
    return upright(face_mesh=face if face is not None else mesh(), **kw)


def feats(lm) -> AbsoluteFeatures:
    return compute_features(lm)


BASE = compute_features(upright())


def test_face_points_count():
    assert len(FACE_POINTS) == len(set(FACE_POINTS)) == 41
    assert FACE_INPUT_LEN == 41 * 3 + 6
    assert SHOULDER_INPUT_LEN == FACE_INPUT_LEN + 7


def test_face_input_length_and_dtype():
    lm = lm_with()
    x = face_input(lm, feats(lm), BASE)
    assert x.shape == (FACE_INPUT_LEN,)
    assert x.dtype == np.float32


def test_face_input_is_translation_and_scale_invariant():
    a = lm_with(mesh())
    b = lm_with(mesh(cx=0.6, cy=0.5, scale=1.5))
    n = len(FACE_POINTS) * 3
    xa = face_input(a, feats(a), BASE)[:n]
    xb = face_input(b, feats(b), BASE)[:n]
    assert np.allclose(xa, xb, atol=1e-5)


def test_relative_part_matches_to_relative():
    lm = lm_with(forehead=Point(640, 280), rotation=rotation_x(15))
    cur = feats(lm)
    rel = to_relative(cur, BASE)
    n = len(FACE_POINTS) * 3
    x = face_input(lm, cur, BASE)
    assert x[n:n + 3] == pytest.approx(
        [rel["face_scale_ratio"], rel["head_top_ratio"], rel["head_pitch_delta_deg"] / 30], abs=1e-3
    )


def test_head_angles_pitch_matches_features():
    pitch, yaw, roll = head_angles(rotation_x(20))
    assert pitch == pytest.approx(20, abs=1e-6)
    assert yaw == pytest.approx(0, abs=1e-6)
    assert roll == pytest.approx(0, abs=1e-6)


def test_shoulder_input_none_when_low_visibility():
    lm = lm_with(shoulder_a=Point(540, 500, 0.3))
    assert shoulder_input(lm, feats(lm), BASE) is None
    name, x = choose_input(lm, feats(lm), BASE)
    assert name == "face"
    assert x.shape == (FACE_INPUT_LEN,)


def test_shoulder_input_used_when_visible():
    lm = lm_with()
    name, x = choose_input(lm, feats(lm), BASE)
    assert name == "face_shoulder"
    assert x.shape == (SHOULDER_INPUT_LEN,)


def test_shoulder_input_none_when_baseline_has_no_shoulders():
    base = AbsoluteFeatures(face_scale=BASE.face_scale, head_top=BASE.head_top, head_pitch_deg=BASE.head_pitch_deg)
    lm = lm_with()
    assert shoulder_input(lm, feats(lm), base) is None


def test_choose_input_none_without_face_mesh():
    lm = upright()
    assert choose_input(lm, feats(lm), BASE) is None


def test_image_size_used_for_pixels():
    # 정규화 좌표는 x·y 축척이 달라서, 이미지 크기를 곱해 픽셀로 바꾼 뒤 정규화한다
    lm = lm_with()
    assert lm.image_width == IMAGE_W and lm.image_height == IMAGE_H
    x = face_input(lm, feats(lm), BASE)
    i234 = FACE_POINTS.index(234)
    i454 = FACE_POINTS.index(454)
    assert x[i234 * 3] == pytest.approx(-0.5, abs=1e-5)
    assert x[i454 * 3] == pytest.approx(0.5, abs=1e-5)
