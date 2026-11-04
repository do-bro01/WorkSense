"""랜드마크 → 절대 특징값 → 기준 대비 비율·차이 (docs/specs/자세분석_프로세스.md 4장, 데이터형식 v1.0).

좌표는 픽셀이고 화면 y는 위가 0이다.
"""

import math

import pytest

from backend.app.schemas import CalibrationBaseline, PostureFeatures
from posture.features import AbsoluteFeatures, Landmarks, Point, baseline_from, compute_features, to_relative

IMAGE_W, IMAGE_H = 1280, 720


def upright(**kw) -> Landmarks:
    """바른 자세: 얼굴 폭 128px(화면의 0.1), 이마 끝 y=216(0.3), 어깨 폭 200px, 코는 어깨선보다 150px 위."""
    base = dict(
        face_left=Point(576, 330),
        face_right=Point(704, 330),
        forehead=Point(640, 216),
        rotation=rotation_x(0),
        nose=Point(640, 350),
        shoulder_a=Point(540, 500),
        shoulder_b=Point(740, 500),
        image_width=IMAGE_W,
        image_height=IMAGE_H,
    )
    return Landmarks(**(base | kw))


def rotation_x(deg: float) -> list[list[float]]:
    r = math.radians(deg)
    return [[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]]


# ---------- 절대 특징값 ----------


def test_upright_values():
    f = compute_features(upright())
    assert f.face_scale == pytest.approx(0.1)
    assert f.head_top == pytest.approx(0.3)
    assert f.head_pitch_deg == pytest.approx(0.0)
    assert f.neck == pytest.approx(0.75)
    assert f.shoulder_height == pytest.approx(500 / IMAGE_H)
    assert f.shoulder_tilt_deg == pytest.approx(0.0)


def test_face_scale_is_relative_to_image_width_not_shoulders():
    # 어깨 폭이 바뀌어도 얼굴 폭 ÷ 화면 폭은 그대로다
    f = compute_features(upright(shoulder_a=Point(440, 500), shoulder_b=Point(840, 500)))
    assert f.face_scale == pytest.approx(0.1)


def test_face_closer_increases_face_scale():
    assert compute_features(upright(face_left=Point(540, 330), face_right=Point(740, 330))).face_scale > 0.1


def test_head_top_lower_on_screen_is_larger():
    assert compute_features(upright(forehead=Point(640, 300))).head_top > 0.3


def test_pitch_from_rotation_matrix_is_positive_when_bowing():
    # M1: 숙이면 +, 부호를 뒤집지 않는다
    assert compute_features(upright(rotation=rotation_x(10))).head_pitch_deg == pytest.approx(10)


def test_head_dropping_toward_shoulders_decreases_neck():
    assert compute_features(upright(nose=Point(640, 420))).neck < 0.75


def test_shoulders_lower_on_screen_increase_shoulder_height():
    f = compute_features(upright(shoulder_a=Point(540, 560), shoulder_b=Point(740, 560)))
    assert f.shoulder_height > 500 / IMAGE_H


def test_screen_right_shoulder_lower_is_positive_tilt_regardless_of_order():
    lower_right = dict(shoulder_a=Point(540, 500), shoulder_b=Point(740, 520))
    swapped = dict(shoulder_a=Point(740, 520), shoulder_b=Point(540, 500))
    assert compute_features(upright(**lower_right)).shoulder_tilt_deg > 0
    assert compute_features(upright(**swapped)).shoulder_tilt_deg > 0


@pytest.mark.parametrize("field", ["face_left", "face_right", "forehead", "rotation"])
def test_frame_without_face_values_is_dropped(field):
    assert compute_features(upright(**{field: None})) is None


@pytest.mark.parametrize("field", ["shoulder_a", "shoulder_b"])
def test_hidden_shoulder_keeps_face_values_and_drops_shoulder_values(field):
    # 노트북 카메라는 어깨가 화면 아래로 잘리는 경우가 많다. 얼굴만 있어도 쓸 수 있는 프레임이다.
    p = getattr(upright(), field)
    f = compute_features(upright(**{field: Point(p.x, p.y, visibility=0.4)}))
    assert f is not None and f.face_scale == pytest.approx(0.1)
    assert f.neck is None and f.shoulder_height is None and f.shoulder_tilt_deg is None


def test_no_pose_at_all_keeps_face_values():
    f = compute_features(upright(nose=None, shoulder_a=None, shoulder_b=None))
    assert f is not None and f.head_top == pytest.approx(0.3) and f.shoulder_height is None


def test_hidden_nose_drops_only_neck():
    f = compute_features(upright(nose=Point(640, 350, visibility=0.3)))
    assert f.neck is None and f.shoulder_height is not None


def test_overlapping_shoulders_drop_shoulder_values():
    f = compute_features(upright(shoulder_a=Point(640, 500), shoulder_b=Point(640, 500)))
    assert f is not None and f.shoulder_height is None


# ---------- 기준값 (calibration) ----------


def feat(face=0.1, top=0.3, pitch=0.0, neck=0.75, height=0.7, tilt=0.0) -> AbsoluteFeatures:
    return AbsoluteFeatures(face, top, pitch, neck, height, tilt)


def test_baseline_is_median_so_one_outlier_does_not_move_it():
    base = baseline_from([feat(top=0.30), feat(top=0.31), feat(top=0.90)])
    assert base.head_top == pytest.approx(0.31)


def test_baseline_drops_shoulder_values_when_shoulders_were_mostly_hidden():
    no_shoulder = feat(neck=None, height=None, tilt=None)
    base = baseline_from([feat(), no_shoulder, no_shoulder])
    assert base.face_scale == pytest.approx(0.1)
    assert base.neck is None and base.shoulder_height is None and base.shoulder_tilt_deg is None


def test_baseline_keeps_shoulder_values_from_frames_that_had_them():
    base = baseline_from([feat(neck=0.70), feat(neck=0.80), feat(neck=None, height=None, tilt=None)])
    assert base.neck == pytest.approx(0.75)


def test_baseline_needs_samples():
    with pytest.raises(ValueError):
        baseline_from([])


def test_baseline_fits_server_format():
    base = baseline_from([feat(), feat(neck=None, height=None, tilt=None)])
    CalibrationBaseline.model_validate(base.as_baseline())


# ---------- 기준 대비 비율·차이 ----------


def test_relative_ratios_and_differences():
    base = feat()
    rel = to_relative(feat(face=0.11, top=0.39, pitch=14, neck=0.6, height=0.77, tilt=2), base)
    assert rel["face_scale_ratio"] == pytest.approx(1.1)
    assert rel["head_top_ratio"] == pytest.approx(1.3)
    assert rel["head_pitch_delta_deg"] == pytest.approx(14)
    assert rel["neck_ratio"] == pytest.approx(0.8)
    assert rel["shoulder_height_ratio"] == pytest.approx(1.1)
    assert rel["shoulder_tilt_delta_deg"] == pytest.approx(2)
    PostureFeatures.model_validate(rel)


def test_same_as_baseline_is_one_and_zero():
    rel = to_relative(feat(), feat())
    assert rel["face_scale_ratio"] == pytest.approx(1.0) and rel["head_pitch_delta_deg"] == pytest.approx(0.0)


def test_shoulder_values_left_out_when_missing_now_or_in_baseline():
    no_shoulder = feat(neck=None, height=None, tilt=None)
    for current, base in [(no_shoulder, feat()), (feat(), no_shoulder)]:
        rel = to_relative(current, base)
        assert "neck_ratio" not in rel and "shoulder_height_ratio" not in rel and "shoulder_tilt_delta_deg" not in rel
        PostureFeatures.model_validate(rel)
