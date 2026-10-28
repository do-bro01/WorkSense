import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.store import store

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "examples"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def clean_store():
    store.reset()
    yield
    store.reset()


client = TestClient(app)


def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_context_is_empty_before_any_data():
    res = client.get("/api/context/current")
    assert res.status_code == 200
    body = res.json()
    assert body["environment"]["co2_ppm"] is None
    assert body["posture"]["state"] == "unknown"
    assert body["recommendation"] is None


def test_sensor_reading_shows_up_in_context():
    assert client.post("/api/sensors", json=load("sensors.json")).status_code == 202
    env = client.get("/api/context/current").json()["environment"]
    assert env["co2_ppm"] == 812
    assert env["temperature_c"] == 24.6
    assert env["updated_at"] is not None


def test_posture_sample_shows_up_in_context():
    assert client.post("/api/posture", json=load("posture_ok.json")).status_code == 202
    body = client.get("/api/context/current").json()
    assert body["posture"]["features"]["face_scale_ratio"] == 1.12
    assert body["mode"]["camera_mode"] == "continuous"


def test_invalid_sensor_payload_is_rejected():
    res = client.post("/api/sensors", json={"device_id": "esp32-01", "co2": 800})
    assert res.status_code == 422


def test_calibration_round_trip():
    assert client.get("/api/calibration/latest").status_code == 404
    saved = client.post("/api/calibration", json=load("calibration.json"))
    assert saved.status_code == 201
    assert saved.json()["id"] == 1
    res = client.get("/api/calibration/latest")
    assert res.status_code == 200
    assert res.json()["id"] == 1
    assert res.json()["baseline"]["face_scale"] == 0.412


def test_posture_response_tells_latest_calibration_id():
    # 자세 분석 프로세스는 이 값이 자기가 쓰는 기준값 번호와 다르면 기준값을 다시 받는다.
    res = client.post("/api/posture", json=load("posture_ok.json"))
    assert res.json()["latest_calibration_id"] is None
    client.post("/api/calibration", json=load("calibration.json"))
    client.post("/api/calibration", json=load("calibration.json"))
    res = client.post("/api/posture", json=load("posture_ok.json"))
    assert res.json()["latest_calibration_id"] == 2


def test_paused_sample_fills_pause_reason():
    client.post("/api/posture", json=load("posture_paused.json"))
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] is True
    assert mode["pause_reason"] == "screen_locked"
