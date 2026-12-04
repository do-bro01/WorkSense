"""설정 화면 API (설계 2026-11-13 6.9). 정해진 값만 받고, DB에 남겨 서버를 다시 켜도 유지한다."""

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.conftest import FakeClock
from backend.tests.test_api import BAD_F, GOOD_F, post_posture

DEFAULTS = {"posture_warning_after_sec": 10, "looking_down_caution_min": 20, "camera_mode": None, "camera_interval_sec": 10}


def test_settings_default_from_yaml(client):
    body = client.get("/api/settings").json()
    assert {k: body[k] for k in DEFAULTS} == DEFAULTS


def test_settings_put_applies_to_tracker(client, clock):
    assert client.put("/api/settings", json=DEFAULTS | {"posture_warning_after_sec": 60}).status_code == 200
    post_posture(client, clock, GOOD_F)
    for _ in range(45):
        clock.advance(1)
        post_posture(client, clock, BAD_F)
    assert client.get("/api/context/current").json()["posture"]["state"] == "good"  # 60초 전
    for _ in range(16):
        clock.advance(1)
        post_posture(client, clock, BAD_F)
    assert client.get("/api/context/current").json()["posture"]["state"] == "warning"


def test_settings_accepts_10_seconds(client):
    assert client.put("/api/settings", json=DEFAULTS | {"posture_warning_after_sec": 30}).status_code == 200
    assert client.put("/api/settings", json=DEFAULTS | {"posture_warning_after_sec": 10}).status_code == 200
    assert client.get("/api/settings").json()["posture_warning_after_sec"] == 10


def test_settings_invalid_422(client):
    assert client.put("/api/settings", json=DEFAULTS | {"posture_warning_after_sec": 45}).status_code == 422
    assert client.put("/api/settings", json=DEFAULTS | {"camera_interval_sec": 7}).status_code == 422
    assert client.put("/api/settings", json=DEFAULTS | {"camera_mode": "sometimes"}).status_code == 422


def test_settings_persist_after_restart(db_path):
    clock = FakeClock()
    TestClient(create_app(db_path=db_path, clock=clock)).put(
        "/api/settings", json=DEFAULTS | {"looking_down_caution_min": 10, "camera_mode": "interval", "camera_interval_sec": 30}
    )
    again = TestClient(create_app(db_path=db_path, clock=clock))
    body = again.get("/api/settings").json()
    assert body["looking_down_caution_min"] == 10 and body["camera_mode"] == "interval" and body["camera_interval_sec"] == 30
    assert again.app.state.posture.tracker.rule.looking_down.caution_after_min == 10


def test_control_includes_camera_settings(client):
    assert client.get("/api/control").json()["camera_mode"] is None
    client.put("/api/settings", json=DEFAULTS | {"camera_mode": "interval", "camera_interval_sec": 5})
    body = client.get("/api/control").json()
    assert body["camera_mode"] == "interval" and body["camera_interval_sec"] == 5
