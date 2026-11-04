"""랜드마크 → 절대 특징값 (docs/specs/자세분석_프로세스.md 4장).

좌표는 픽셀이고 화면 y는 위가 0이다.
"""

import math

import pytest

from posture.features import Landmarks, Point, compute_features

IMAGE_H = 720


def upright(**kw) -> Landmarks:
    """바른 자세: 어깨 폭 200px, 얼굴 폭 100px, 코는 어깨선보다 150px 위."""
    base = dict(
        nose=Point(640, 350),
        shoulder_a=Point(540, 500),
        shoulder_b=Point(740, 500),
        face_left=Point(590, 330),
        face_right=Point(690, 330),
        forehead=Point(640, 250),
        rotation=None,
        image_height=IMAGE_H,
    )
    return Landmarks(**(base | kw))


def rotation_x(deg: float) -> list[list[float]]:
    r = math.radians(deg)
    return [[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]]


def test_upright_values():
    f = compute_features(upright())
    assert f.face_scale == pytest.approx(0.5)
    assert f.neck == pytest.approx(0.75)
    assert f.shoulder_height == pytest.approx(500 / IMAGE_H)
    assert f.shoulder_tilt_deg == pytest.approx(0.0)
    assert f.head_top == pytest.approx(250 / IMAGE_H)
    assert f.head_pitch_deg is None  # 회전 행렬이 없으면 pitch도 없다


def test_face_closer_increases_face_scale():
    f = compute_features(upright(face_left=Point(570, 330), face_right=Point(710, 330)))
    assert f.face_scale > 0.5


def test_head_dropping_toward_shoulders_decreases_neck():
    f = compute_features(upright(nose=Point(640, 420)))
    assert f.neck < 0.75


def test_shoulders_lower_on_screen_increase_shoulder_height():
    f = compute_features(upright(shoulder_a=Point(540, 560), shoulder_b=Point(740, 560)))
    assert f.shoulder_height > 500 / IMAGE_H


def test_screen_right_shoulder_lower_is_positive_tilt_regardless_of_order():
    # 화면 오른쪽(x가 큰) 어깨가 더 낮으면 + (데이터형식.md 2번). 어느 어깨가 a/b인지와 무관하다.
    lower_right = dict(shoulder_a=Point(540, 500), shoulder_b=Point(740, 520))
    swapped = dict(shoulder_a=Point(740, 520), shoulder_b=Point(540, 500))
    assert compute_features(upright(**lower_right)).shoulder_tilt_deg > 0
    assert compute_features(upright(**swapped)).shoulder_tilt_deg > 0


def test_head_top_lower_on_screen_is_larger():
    f = compute_features(upright(forehead=Point(640, 300)))
    assert f.head_top > 250 / IMAGE_H


def test_pitch_from_rotation_matrix():
    f = compute_features(upright(rotation=rotation_x(10)))
    assert abs(f.head_pitch_deg) == pytest.approx(10, abs=1e-6)


@pytest.mark.parametrize("field", ["nose", "shoulder_a", "shoulder_b"])
def test_low_visibility_frame_is_dropped(field):
    p = upright().__getattribute__(field)
    assert compute_features(upright(**{field: Point(p.x, p.y, visibility=0.4)})) is None


def test_missing_face_is_dropped():
    assert compute_features(upright(face_left=None, face_right=None)) is None


def test_degenerate_shoulders_are_dropped():
    assert compute_features(upright(shoulder_a=Point(640, 500), shoulder_b=Point(640, 500))) is None


def test_missing_forehead_keeps_other_features():
    f = compute_features(upright(forehead=None))
    assert f is not None and f.head_top is None
