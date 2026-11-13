"""Landmarks가 얼굴·몸 점 좌표 원본도 함께 담는다 (자세 모델 입력과 데이터 수집에 쓴다)."""

from posture.features import compute_features
from posture.tests.test_features import upright

FACE_MESH = tuple((0.5, 0.5, 0.0) for _ in range(478))
POSE_POINTS = tuple((0.5, 0.8, 0.0, 0.9) for _ in range(33))


def test_landmarks_default_raw_none():
    lm = upright()
    assert lm.face_mesh is None
    assert lm.pose_points is None


def test_compute_features_ignores_raw():
    plain = compute_features(upright())
    with_raw = compute_features(upright(face_mesh=FACE_MESH, pose_points=POSE_POINTS))
    assert with_raw == plain
