"""평가용 기록 (PROJECT_GUIDE.md 11장): 알림 방식 전환, 부적절한 알림 표시, 모드별 집계."""

from fastapi.testclient import TestClient

from backend.app.evaluation import compare, mode_stats
from backend.app.main import create_app
from backend.tests.test_api import BAD_F, GOOD_F, away, post_posture, sensor, sit
from backend.tests.test_control import bad_minutes


# ---------- 알림 방식 ----------


def test_notify_mode_defaults_to_combined(client):
    assert client.get("/api/settings/notify-mode").json()["mode"] == "combined"
    assert client.get("/api/context/current").json()["mode"]["notify_mode"] == "combined"


def test_notify_mode_can_be_switched_and_survives_restart(db_path, clock):
    first = TestClient(create_app(db_path=db_path, clock=clock))
    res = first.post("/api/settings/notify-mode", json={"mode": "separate"})
    assert res.status_code == 200 and res.json()["mode"] == "separate"
    again = TestClient(create_app(db_path=db_path, clock=clock))
    assert again.get("/api/settings/notify-mode").json()["mode"] == "separate"


def test_unknown_notify_mode_is_rejected(client):
    assert client.post("/api/settings/notify-mode", json={"mode": "loud"}).status_code == 422


def test_separate_mode_records_and_notifies_each_alert(db_path, clock):
    sent = []
    client = TestClient(create_app(db_path=db_path, clock=clock, notify=lambda t, b: sent.append(b)))
    client.post("/api/settings/notify-mode", json={"mode": "separate"})
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    sit(client, clock, 25 * 60)  # 자세 단독 권고는 작업 20분 이후
    bad_minutes(client, clock, 5)
    log = client.get("/api/interventions").json()
    assert {r["action"] for r in log} == {"fix_posture", "ventilate"}
    assert all(r["notify_mode"] == "separate" for r in log)
    assert len(sent) == 2


# ---------- 부적절한 알림 표시 ----------


def make_alert(client, clock) -> dict:
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    bad_minutes(client, clock, 5)
    return client.get("/api/interventions").json()[0]


def test_alert_can_be_marked_inappropriate_and_unmarked(client, clock):
    alert = make_alert(client, clock)
    assert alert["inappropriate"] is False
    res = client.post(f"/api/interventions/{alert['id']}/feedback", json={"inappropriate": True})
    assert res.status_code == 200
    assert client.get("/api/interventions").json()[0]["inappropriate"] is True
    summary = client.get("/api/interventions/summary").json()
    assert summary["overall"]["inappropriate"] == 1
    assert summary["by_mode"]["combined"]["total"] == 1
    client.post(f"/api/interventions/{alert['id']}/feedback", json={"inappropriate": False})
    assert client.get("/api/interventions").json()[0]["inappropriate"] is False


def test_feedback_for_unknown_alert_is_404(client):
    assert client.post("/api/interventions/999/feedback", json={"inappropriate": True}).status_code == 404


# ---------- 모드별 집계 (평가 보고서) ----------


def work_session(client, clock):
    """나쁜 자세 + CO2 높음으로 30분 일하고 31분 자리를 비워 세션을 끝낸다."""
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    sit(client, clock, 25 * 60)
    bad_minutes(client, clock, 5)
    client.post("/api/sensors", json=sensor(co2=700))
    away(client, clock, 31 * 60)


def test_mode_stats_compare_alerts_per_work_hour(db_path, clock):
    app = create_app(db_path=db_path, clock=clock)
    client = TestClient(app)
    work_session(client, clock)
    client.post("/api/settings/notify-mode", json={"mode": "separate"})
    clock.advance(60 * 60)  # 쿨다운이 끝나게
    work_session(client, clock)

    stats = {s.mode: s for s in mode_stats(app.state.db)}
    assert stats["combined"].sessions == 1 and stats["separate"].sessions == 1
    assert stats["combined"].alerts == 1
    assert stats["separate"].alerts == 2
    assert stats["combined"].work_minutes > 25
    result = compare(stats)
    assert result is not None and 0.4 < result < 0.6, "묶은 모드가 알림 수를 약 절반으로 줄였다"
