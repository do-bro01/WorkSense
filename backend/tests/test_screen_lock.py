"""화면 잠금 (PROJECT_GUIDE.md 7장): 권고 보류, 카메라 닫기 신호, 작업 시간은 자리 비움으로 센다."""

import plistlib

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.screen_lock import ScreenLockMonitor, parse_ioreg
from backend.tests.test_api import GOOD_F, post_posture, sensor
from backend.tests.test_control import bad_minutes


def ioreg(users) -> bytes:
    return plistlib.dumps({"IOConsoleUsers": users})


# ---------- 맥 ioreg 해석 ----------


def test_macos_unlocked_session_has_no_lock_key():
    assert parse_ioreg(ioreg([{"kCGSSessionOnConsoleKey": True, "kCGSSessionUserNameKey": "me"}])) is False


def test_macos_locked_session():
    assert parse_ioreg(ioreg([{"kCGSSessionOnConsoleKey": True, "CGSSessionScreenIsLocked": True}])) is True


def test_macos_without_console_user_is_unknown():
    assert parse_ioreg(plistlib.dumps({})) is None
    assert parse_ioreg(b"not a plist") is None


# ---------- 확인 주기 ----------


def test_monitor_caches_result_for_a_few_seconds():
    calls, now = [], [0.0]

    def check():
        calls.append(1)
        return True

    m = ScreenLockMonitor(check, cache_sec=5, monotonic=lambda: now[0])
    assert m.locked() is True
    now[0] = 3
    m.locked()
    assert len(calls) == 1
    now[0] = 6
    m.locked()
    assert len(calls) == 2


def test_unknown_counts_as_unlocked():
    assert ScreenLockMonitor(lambda: None).locked() is False


def test_checker_error_counts_as_unlocked():
    def broken():
        raise OSError("ioreg 없음")

    assert ScreenLockMonitor(broken).locked() is False


# ---------- 서버 ----------


def app_with_lock(db_path, clock, state):
    # 확인 주기(5초)는 실제 시간 기준이라 테스트에서는 캐시 없이 매번 확인한다
    monitor = ScreenLockMonitor(lambda: state["locked"], cache_sec=0)
    return TestClient(create_app(db_path=db_path, clock=clock, screen_lock=monitor))


def test_locked_screen_shows_in_control_and_mode(db_path, clock):
    state = {"locked": True}
    client = app_with_lock(db_path, clock, state)
    assert client.get("/api/control").json()["screen_locked"] is True
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] is True and mode["pause_reason"] == "screen_locked"
    assert mode["controlled"] is False, "대시보드에서 켠 일시정지가 아니라 다시 시작 버튼은 없다"


def test_no_recommendation_while_screen_locked(db_path, clock):
    state = {"locked": False}
    client = app_with_lock(db_path, clock, state)
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    state["locked"] = True
    bad_minutes(client, clock, 5)
    assert client.get("/api/context/current").json()["recommendation"] is None


def test_server_without_lock_checker_is_never_locked(client):
    assert client.get("/api/control").json()["screen_locked"] is False


def test_screen_locked_samples_count_as_away_but_meeting_does_not(client, clock):
    def run(reason):
        post_posture(client, clock, GOOD_F)
        for _ in range(36):  # 3분
            clock.advance(5)
            payload = {"captured_at": clock().isoformat(), "status": "paused", "camera_mode": "continuous", "pause_reason": reason}
            client.post("/api/posture", json=payload)
        clock.advance(5)
        post_posture(client, clock, GOOD_F)
        return client.get("/api/context/current").json()["session"]["break_count"]

    assert run("meeting") == 0, "회의 중에는 자리에 있는 것으로 본다"
    assert run("screen_locked") == 1, "화면 잠금 3분은 휴식(2분 이상 자리 비움)이다"
