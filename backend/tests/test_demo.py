"""발표 시연 시나리오가 의도한 흐름대로 흘러가는지 (backend/app/demo.py)."""

from datetime import datetime

from fastapi.testclient import TestClient

from backend.app.demo import demo_records
from backend.app.main import create_app
from backend.app.schemas import PostureSampleIn, SensorReadingIn
from backend.tests.conftest import FakeClock


def play(db_path):
    rows = demo_records()
    clock = FakeClock(datetime.fromisoformat(rows[0]["t"]))
    sent = []
    client = TestClient(create_app(db_path=db_path, clock=clock, notify=lambda t, b: sent.append(b)))
    for r in rows:
        clock.now = datetime.fromisoformat(r["t"])
        if r["kind"] == "sensor":
            assert client.post("/api/sensors", json=r["data"]).status_code == 202
        else:
            assert client.post("/api/posture", json=r["data"] | {"captured_at": r["t"]}).status_code == 202
    return client, sent


def test_demo_rows_match_the_data_format():
    for r in demo_records():
        if r["kind"] == "sensor":
            SensorReadingIn.model_validate(r["data"])
        else:
            PostureSampleIn.model_validate(r["data"] | {"captured_at": r["t"]})


def test_demo_is_deterministic():
    assert demo_records() == demo_records()


def test_demo_tells_the_figure2_story(db_path):
    client, sent = play(db_path)
    log = list(reversed(client.get("/api/interventions").json()))
    actions = [r["action"] for r in log]
    assert actions == ["take_break_and_ventilate", "turn_on_light"], actions
    assert [r["outcome"] for r in log] == ["followed", "followed"]
    assert any("CO2" in reason for reason in log[0]["reasons"])
    assert len(sent) == 2, "권고마다 알림 1개"
    session = client.get("/api/context/current").json()["session"]
    assert session["active"] and session["break_count"] == 1
