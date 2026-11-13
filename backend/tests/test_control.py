"""회의 모드·사용자 일시정지 (PROJECT_GUIDE.md 7장, docs/데이터형식.md 6번)."""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.control import Control
from backend.tests.test_api import BAD_F, GOOD_F, post_posture, sensor

T0 = datetime(2026, 11, 4, 5, 0, tzinfo=timezone.utc)


# ---------- 순수 로직 ----------


def test_starts_not_paused():
    state = Control(60).state(T0)
    assert state.paused is False
    assert state.reason is None and state.until is None


def test_pause_sets_reason_and_auto_resume_time():
    state = Control(60).set(T0, True, "meeting")
    assert state.paused is True
    assert state.reason == "meeting"
    assert state.since == T0
    assert state.until == T0 + timedelta(minutes=60)


def test_auto_resumes_after_configured_minutes():
    control = Control(60)
    control.set(T0, True, "user")
    assert control.state(T0 + timedelta(minutes=59)).paused is True
    assert control.state(T0 + timedelta(minutes=60)).paused is False


def test_zero_minutes_disables_auto_resume():
    control = Control(0)
    state = control.set(T0, True, "meeting")
    assert state.until is None
    assert control.state(T0 + timedelta(hours=10)).paused is True


def test_resume_clears_state():
    control = Control(60)
    control.set(T0, True, "meeting")
    state = control.set(T0 + timedelta(minutes=5), False)
    assert state.paused is False and state.reason is None


def test_pausing_again_restarts_timer():
    control = Control(60)
    control.set(T0, True, "meeting")
    later = T0 + timedelta(minutes=50)
    assert control.set(later, True, "user").until == later + timedelta(minutes=60)


# ---------- API ----------


def test_control_starts_not_paused(client):
    body = client.get("/api/control").json()
    assert body == {
        "paused": False,
        "pause_reason": None,
        "since": None,
        "until": None,
        "screen_locked": False,
        "camera_mode": None,  # 설정 화면에서 고르지 않으면 자세 분석의 OS 기본값
        "camera_interval_sec": None,
    }


def test_meeting_mode_shows_in_context(client, clock):
    res = client.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    assert res.status_code == 200
    assert res.json()["paused"] is True
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] is True
    assert mode["pause_reason"] == "meeting"
    assert mode["controlled"] is True
    assert mode["paused_until"] is not None
    assert client.get("/api/control").json()["pause_reason"] == "meeting"


def test_resume_clears_mode(client):
    client.post("/api/control", json={"paused": True, "pause_reason": "user"})
    client.post("/api/control", json={"paused": False})
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] is False and mode["controlled"] is False


def test_invalid_control_payloads_are_rejected(client):
    assert client.post("/api/control", json={"paused": True}).status_code == 422
    assert client.post("/api/control", json={"paused": False, "pause_reason": "meeting"}).status_code == 422
    # 화면 잠금·카메라 사용 불가는 자세 분석 프로세스가 알리는 것이라 대시보드에서 켤 수 없다
    assert client.post("/api/control", json={"paused": True, "pause_reason": "screen_locked"}).status_code == 422


def bad_minutes(client, clock, minutes):
    """자세 악화 + CO2 높음 상태로 minutes분 진행한다 (그림 2 상황)."""
    for _ in range(int(minutes * 12)):
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, BAD_F)


def test_control_pause_holds_recommendation_even_if_camera_still_sends(client, clock):
    # 자세 분석 프로세스가 아직 일시정지를 읽지 않아 ok 샘플을 보내도, 서버가 바로 보류한다
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    client.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    bad_minutes(client, clock, 5)
    body = client.get("/api/context/current").json()
    assert body["recommendation"] is None
    assert any(i["type"] == "co2" for i in body["issues"]), "문제 목록은 계속 보여준다"

    client.post("/api/control", json={"paused": False})
    bad_minutes(client, clock, 0.5)
    rec = client.get("/api/context/current").json()["recommendation"]
    assert rec is not None and rec["action"] == "take_break_and_ventilate"


def test_control_auto_resumes_after_60_minutes(client, clock):
    client.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    clock.advance(59 * 60)
    assert client.get("/api/control").json()["paused"] is True
    clock.advance(60)
    assert client.get("/api/control").json()["paused"] is False
    assert client.get("/api/context/current").json()["mode"]["paused"] is False
