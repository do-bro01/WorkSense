"""분석 루프 통합 확인: 가짜 카메라·검출기 + 실제 서버 앱(임시 DB) + 라이브 허브.

기준값이 없으면 카메라를 열지 않고 기다리고, 웹 기준값 요청이 오면 카메라를 열어 등록한 뒤 샘플을 보낸다.
"""

import argparse

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("mediapipe")

from fastapi.testclient import TestClient  # noqa: E402

import posture.__main__ as main_mod  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from posture.client import ServerApi  # noqa: E402
from posture.live import LiveHub  # noqa: E402
from posture.tests.test_features import upright  # noqa: E402
from posture.tests.test_landmarks_raw import FACE_MESH, POSE_POINTS  # noqa: E402


class FakeCamera:
    backend_name = "FAKE"

    def __init__(self):
        self._open = False
        self.opened = 0

    @property
    def is_open(self):
        return self._open

    def open(self):
        self._open = True
        self.opened += 1

    def close(self):
        self._open = False

    def read(self):
        return np.full((720, 1280, 3), 128, dtype=np.uint8) if self._open else None

    def looks_blocked(self, frame):
        return False


class FakeDetector:
    def detect(self, frame):
        return upright(face_mesh=FACE_MESH, pose_points=POSE_POINTS)

    def close(self):
        pass


def args(**kw):
    base = dict(mode="continuous", interval=10, rate=20.0, camera=0, backend=None, preview=False, verbose=False)
    return argparse.Namespace(**(base | kw))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "CONTROL_SEC", 0.3)
    monkeypatch.setattr(main_mod, "LIVE_RATE", 20.0)
    app = create_app(db_path=tmp_path / "t.db")
    api = ServerApi(TestClient(app))
    hub = LiveHub(dataset_root=tmp_path / "dataset")
    frames = []
    orig = hub.publish
    hub.publish = lambda payload, jpeg=None: (frames.append(payload), orig(payload, jpeg))
    cam = FakeCamera()
    runner = main_mod.Runner(api, args(), hub, cam=cam, detector=FakeDetector())
    runner.cal_countdown, runner.cal_seconds = 0.0, 0.4
    return runner, api, hub, cam, app, frames


def test_waits_without_calibration_and_keeps_camera_closed(setup):
    runner, api, hub, cam, app, frames = setup
    runner.check_server(force=True)
    for _ in range(3):
        runner.step()
    assert cam.opened == 0
    assert runner.analyzer is None
    assert app.state.db.count("posture_readings") == 0


def test_web_calibration_then_samples(setup):
    runner, api, hub, cam, app, frames = setup
    runner.check_server(force=True)
    assert hub.request_calibration()
    for _ in range(10):
        runner.step()
        if any(f["status"] == "ok" for f in frames) and app.state.db.count("posture_readings") > 0:
            break
    assert cam.opened >= 1
    assert api.latest_calibration() is not None
    assert runner.analyzer is not None
    assert app.state.db.count("posture_readings") > 0
    assert any(f["status"] == "waiting_calibration" for f in frames)
    assert any(f["status"] == "ok" and f["features"]["head_top_ratio"] == 1.0 for f in frames)
    assert not hub.wants_camera()


def test_paused_closes_camera_and_publishes(setup):
    runner, api, hub, cam, app, frames = setup
    api.http.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    runner.check_server(force=True)
    runner.step()
    assert not cam.is_open
    assert frames[-1]["status"] == "paused" and frames[-1]["pause_reason"] == "meeting"


def test_server_down_keeps_live_view(tmp_path, monkeypatch):
    import httpx

    monkeypatch.setattr(main_mod, "CONTROL_SEC", 0.3)
    monkeypatch.setattr(main_mod, "LIVE_RATE", 20.0)
    hub = LiveHub(dataset_root=tmp_path)
    frames = []
    hub.publish = lambda payload, jpeg=None: frames.append(payload)
    with httpx.Client(base_url="http://127.0.0.1:9", timeout=0.2) as http:
        runner = main_mod.Runner(ServerApi(http), args(), hub, cam=FakeCamera(), detector=FakeDetector())
        hub._viewers = 1  # 라이브 뷰 시청자 하나
        runner.check_server(force=True)
        runner.step()
    assert frames and frames[-1]["status"] == "waiting_calibration"
    assert len(frames[-1]["face"]) == 478


class FakeClassifier:
    def classify(self, lm, current, base):
        return "face_shoulder", {"good": 0.05, "closer": 0.05, "neck_forward": 0.8, "slouch": 0.05, "looking_down": 0.05}


def test_model_probs_reach_live_view_and_samples(setup, monkeypatch):
    runner, api, hub, cam, app, frames = setup
    sent = []
    orig_send = api.send
    monkeypatch.setattr(api, "send", lambda sample: (sent.append(sample), orig_send(sample))[1])
    runner.classifier = FakeClassifier()
    hub.request_calibration()
    runner.check_server(force=True)
    for _ in range(10):
        runner.step()
        if any(s.get("posture_class") for s in sent):
            break
    ok = [f for f in frames if f["status"] == "ok"]
    assert ok and ok[-1]["model"]["name"] == "face_shoulder"
    assert ok[-1]["model"]["probs"]["neck_forward"] == 0.8
    with_model = [s for s in sent if s.get("posture_class")]
    assert with_model and with_model[-1]["label"] == "bad" and with_model[-1]["model"] == "face_shoulder"
