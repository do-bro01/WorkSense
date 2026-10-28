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
    assert client.post("/api/calibration", json=load("calibration.json")).status_code == 201
    res = client.get("/api/calibration/latest")
    assert res.status_code == 200
    assert res.json()["baseline"]["face_scale"] == 0.412
