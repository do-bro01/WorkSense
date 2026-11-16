"""라이브 뷰 로컬 서버 (설계 4.2). 실제 HTTP로 SSE와 수집 API를 시험한다."""

import json
import threading
import time
from datetime import datetime, timezone

import httpx
import pytest

from posture.features import compute_features
from posture.live import LiveHub, LiveServer
from posture.tests.test_features import upright
from posture.tests.test_landmarks_raw import FACE_MESH, POSE_POINTS

NOW = datetime(2026, 11, 15, 14, 0, tzinfo=timezone.utc)


@pytest.fixture
def live(tmp_path):
    hub = LiveHub(dataset_root=tmp_path)
    server = LiveServer(hub, 0)
    port = server.start()
    yield hub, f"http://127.0.0.1:{port}", tmp_path
    server.stop()


def events(response):
    """SSE 응답에서 (이벤트 이름, 데이터)를 차례로 꺼낸다."""
    name = None
    for line in response.iter_lines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            yield name, json.loads(line[6:])
            name = None


def publish_soon(hub, payload, jpeg=None, delay=0.2):
    threading.Timer(delay, lambda: hub.publish(payload, jpeg)).start()


def test_stream_sends_hello_then_frame(live):
    hub, url, _ = live
    hub.set_hello({"connections": {"face_oval": [[10, 338]]}})
    with httpx.Client(timeout=5) as c, c.stream("GET", f"{url}/stream") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        it = events(r)
        assert next(it) == ("hello", {"connections": {"face_oval": [[10, 338]]}})
        publish_soon(hub, {"status": "ok"})
        name, data = next(it)
        assert name == "frame" and data["status"] == "ok" and "jpeg" not in data


def test_video_stream_gets_jpeg(live):
    hub, url, _ = live
    with httpx.Client(timeout=5) as c, c.stream("GET", f"{url}/stream?video=1") as r:
        it = events(r)
        next(it)  # hello
        assert hub.video_viewers == 1
        publish_soon(hub, {"status": "ok"}, jpeg=b"\xff\xd8x")
        _, data = next(it)
        assert data["jpeg"] == "/9h4"


def test_viewer_count_drops_on_disconnect(live):
    hub, url, _ = live
    with httpx.Client(timeout=5) as c, c.stream("GET", f"{url}/stream") as r:
        next(events(r))
        assert hub.viewers == 1 and hub.wants_camera()
    deadline = time.monotonic() + 3
    while hub.viewers and time.monotonic() < deadline:
        hub.publish({"status": "ok"})  # 끊긴 연결은 다음 쓰기에서 알아챈다
        time.sleep(0.05)
    assert hub.viewers == 0
    assert not hub.wants_camera()


def test_calibration_event_reaches_stream(live):
    hub, url, _ = live
    with httpx.Client(timeout=5) as c, c.stream("GET", f"{url}/stream") as r:
        it = events(r)
        next(it)
        threading.Timer(0.2, lambda: hub.publish_event("calibration", {"phase": "countdown", "left": 5})).start()
        assert next(it) == ("calibration", {"phase": "countdown", "left": 5})


def lm_and_features():
    lm = upright(face_mesh=FACE_MESH, pose_points=POSE_POINTS)
    return lm, compute_features(lm)


def test_record_start_stop_writes_file(live):
    hub, url, root = live
    r = httpx.post(f"{url}/record/start", json={"participant": "P3", "framing": "head_only", "pose": "neck_forward"})
    assert r.status_code == 200
    assert hub.wants_camera()
    lm, f = lm_and_features()
    hub.record_add(NOW, lm, f)
    hub.record_add(NOW, lm, f)
    r = httpx.post(f"{url}/record/stop", json={})
    assert r.status_code == 200
    body = r.json()
    assert body["frames"] == 2
    assert body["file"].endswith(".jsonl.gz")
    assert list((root / "P3" / "head_only").glob("neck_forward-*.jsonl.gz"))
    assert not hub.wants_camera()


def test_record_stop_without_frames_returns_zero(live):
    hub, url, root = live
    httpx.post(f"{url}/record/start", json={"participant": "P3", "framing": "shoulders", "pose": "good"})
    body = httpx.post(f"{url}/record/stop", json={}).json()
    assert body == {"frames": 0, "file": None}
    assert not any(root.rglob("*.gz"))


def test_record_discard(live):
    hub, url, root = live
    httpx.post(f"{url}/record/start", json={"participant": "P3", "framing": "shoulders", "pose": "good"})
    lm, f = lm_and_features()
    hub.record_add(NOW, lm, f)
    body = httpx.post(f"{url}/record/stop", json={"discard": True}).json()
    assert body == {"frames": 0, "file": None}
    assert not any(root.rglob("*.gz"))


def test_record_add_ignored_when_not_recording(live):
    hub, _, root = live
    lm, f = lm_and_features()
    hub.record_add(NOW, lm, f)
    assert not any(root.rglob("*.gz"))


@pytest.mark.parametrize("pid", ["../x", "P1/..", "p1"])
def test_record_start_rejects_bad_participant(live, pid):
    _, url, root = live
    r = httpx.post(f"{url}/record/start", json={"participant": pid, "framing": "shoulders", "pose": "good"})
    assert r.status_code == 400
    assert not any(root.parent.rglob("x"))


def test_record_start_rejects_bad_json(live):
    _, url, _ = live
    r = httpx.post(f"{url}/record/start", content=b"{nope", headers={"content-type": "application/json"})
    assert r.status_code == 400


def test_record_start_twice_conflict(live):
    _, url, _ = live
    body = {"participant": "P3", "framing": "shoulders", "pose": "good"}
    assert httpx.post(f"{url}/record/start", json=body).status_code == 200
    assert httpx.post(f"{url}/record/start", json=body).status_code == 409


def test_record_stop_when_idle_conflict(live):
    _, url, _ = live
    assert httpx.post(f"{url}/record/stop", json={}).status_code == 409


def test_calibrate_twice_conflict(live):
    hub, url, _ = live
    assert httpx.post(f"{url}/calibrate", json={}).status_code == 202
    assert hub.wants_camera()
    assert httpx.post(f"{url}/calibrate", json={}).status_code == 409
    assert hub.take_calibration_request() is True
    assert hub.take_calibration_request() is False
    hub.finish_calibration()
    assert httpx.post(f"{url}/calibrate", json={}).status_code == 202


def test_status(live):
    hub, url, _ = live
    hub.set_status(camera="open", calibration_id=4, model="face_shoulder")
    body = httpx.get(f"{url}/status").json()
    assert body["camera"] == "open"
    assert body["calibration_id"] == 4
    assert body["model"] == "face_shoulder"
    assert body["viewers"] == 0
    assert body["recording"] is None


def test_record_progress_lists_saved_segments(live):
    hub, url, _ = live
    lm, f = lm_and_features()
    for pose in ("baseline", "good"):
        httpx.post(f"{url}/record/start", json={"participant": "P4", "framing": "shoulders", "pose": pose})
        hub.record_add(NOW, lm, f)
        httpx.post(f"{url}/record/stop", json={})
    r = httpx.get(f"{url}/record/progress", params={"participant": "P4"})
    assert r.status_code == 200
    assert r.json() == {"segments": {"shoulders/baseline": 1, "shoulders/good": 1}}
    assert httpx.get(f"{url}/record/progress", params={"participant": "P9"}).json() == {"segments": {}}


@pytest.mark.parametrize("pid", ["../x", "", "p1"])
def test_record_progress_rejects_bad_participant(live, pid):
    _, url, _ = live
    assert httpx.get(f"{url}/record/progress", params={"participant": pid}).status_code == 400


def test_unknown_path_404(live):
    _, url, _ = live
    assert httpx.get(f"{url}/nope").status_code == 404


# ---------- 최종 리뷰에서 나온 것 ----------


def test_recording_discarded_when_last_viewer_leaves(live):
    """수집 화면이 새로고침·닫히면(SSE가 모두 끊기면) 기록 중인 구간을 버린다. 카메라가 계속 켜져 있지 않게."""
    hub, url, root = live
    with httpx.Client(timeout=5) as c, c.stream("GET", f"{url}/stream") as r:
        next(events(r))
        assert httpx.post(f"{url}/record/start", json={"participant": "P3", "framing": "shoulders", "pose": "good"}).status_code == 200
        lm, f = lm_and_features()
        hub.record_add(NOW, lm, f)
    deadline = time.monotonic() + 3
    while hub.is_recording() and time.monotonic() < deadline:
        hub.publish({"status": "ok"})
        time.sleep(0.05)
    assert not hub.is_recording()
    assert not hub.wants_camera()
    assert not any(root.rglob("*.gz"))
    # 다시 들어와 시작하면 막히지 않는다
    assert httpx.post(f"{url}/record/start", json={"participant": "P3", "framing": "shoulders", "pose": "good"}).status_code == 200


def test_recording_discarded_after_max_seconds(tmp_path):
    hub = LiveHub(dataset_root=tmp_path, max_record_sec=0.2)
    hub.record_start("P3", "shoulders", "good", NOW)
    lm, f = lm_and_features()
    hub.record_add(NOW, lm, f)
    time.sleep(0.3)
    hub.record_add(NOW, lm, f)
    assert not hub.is_recording()
    assert not any(tmp_path.rglob("*.gz"))


def test_rejects_foreign_host(live):
    _, url, _ = live
    assert httpx.get(f"{url}/status", headers={"Host": "evil.example:8001"}).status_code == 403


def test_rejects_foreign_origin(live):
    _, url, _ = live
    r = httpx.post(f"{url}/calibrate", json={}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_accepts_dashboard_origin(live):
    _, url, _ = live
    r = httpx.post(f"{url}/calibrate", json={}, headers={"Origin": "http://localhost:5173", "Host": "localhost:5173"})
    assert r.status_code == 202


def test_post_requires_json_content_type(live):
    _, url, _ = live
    r = httpx.post(f"{url}/calibrate", content=b"{}", headers={"Content-Type": "text/plain"})
    assert r.status_code == 415
