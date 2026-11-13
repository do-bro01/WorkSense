"""라이브 뷰 frame 이벤트 내용 (설계 4.2)."""

from datetime import datetime, timezone

from posture.features import compute_features, to_relative
from posture.live import frame_payload
from posture.tests.test_features import upright
from posture.tests.test_landmarks_raw import FACE_MESH, POSE_POINTS

T = datetime(2026, 11, 15, 12, 0, 0, 500000, tzinfo=timezone.utc)
LM = upright(face_mesh=FACE_MESH, pose_points=POSE_POINTS)
BASE = compute_features(upright())


def test_ok_payload():
    f = compute_features(LM)
    p = frame_payload(T, "ok", LM, to_relative(f, BASE), BASE)
    assert p["t"] == T.isoformat()
    assert p["status"] == "ok"
    assert p["image"] == {"w": 1280, "h": 720}
    assert len(p["face"]) == 478 and len(p["face"][0]) == 3
    assert len(p["pose"]) == 33 and len(p["pose"][0]) == 4
    assert p["features"]["head_top_ratio"] == 1.0
    assert p["baseline"]["head_top"] == round(BASE.head_top, 4)
    assert p["model"] is None


def test_waiting_calibration_keeps_points():
    p = frame_payload(T, "waiting_calibration", LM, None, None)
    assert p["status"] == "waiting_calibration"
    assert len(p["face"]) == 478
    assert p["features"] is None and p["baseline"] is None


def test_paused_payload_has_no_points():
    p = frame_payload(T, "paused", None, None, BASE, pause_reason="meeting")
    assert p["face"] is None and p["pose"] is None and p["image"] is None
    assert p["pause_reason"] == "meeting"


def test_model_passthrough():
    model = {"name": "face", "probs": {"good": 0.9}}
    p = frame_payload(T, "ok", LM, None, BASE, model=model)
    assert p["model"] == model
