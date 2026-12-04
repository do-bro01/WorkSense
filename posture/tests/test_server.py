"""실제 서버 앱(임시 DB)과 주고받기. 카메라 없이 calibration 등록 → 샘플 전송 → 자세 판정까지 확인한다."""

from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.conftest import FakeClock
from posture.client import ServerApi
from posture.features import AbsoluteFeatures
from posture.modes import pause_reason
from posture.sample import Analyzer, make_sample

BASE = AbsoluteFeatures(face_scale=0.1, head_top=0.3, head_pitch_deg=-2.0, neck=0.75, shoulder_height=0.7, shoulder_tilt_deg=0.0)
GOOD = BASE
HEAD_DOWN = AbsoluteFeatures(face_scale=0.105, head_top=0.39, head_pitch_deg=10.0)  # head_top 1.3배, 어깨 안 보임
CLOSER = AbsoluteFeatures(face_scale=0.108, head_top=0.23, head_pitch_deg=4.0)  # 다가가면 머리가 화면에서 올라간다 (M1)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def api(tmp_path, clock) -> ServerApi:
    return ServerApi(TestClient(create_app(db_path=tmp_path / "t.db", clock=clock)))


def posture_state(api: ServerApi) -> str:
    return api.http.get("/api/context/current").json()["posture"]["state"]


def stream(api: ServerApi, clock: FakeClock, analyzer: Analyzer, features: AbsoluteFeatures, seconds: int) -> int | None:
    """1초 간격으로 같은 자세를 보낸다. 마지막 응답의 latest_calibration_id를 돌려준다."""
    latest = None
    for _ in range(seconds):
        clock.advance(1)
        latest = api.send(analyzer.sample(features, clock.now))
    return latest


def test_no_calibration_yet(api):
    assert api.latest_calibration() is None


def test_calibration_round_trip_without_shoulders(api, clock):
    face_only = AbsoluteFeatures(face_scale=0.1, head_top=0.3, head_pitch_deg=-2.0)
    new_id = api.save_calibration(face_only, clock.now, duration_sec=30, sample_count=60)
    got_id, got = api.latest_calibration()
    assert got_id == new_id and got == face_only


def test_head_down_becomes_warning_after_10s_and_recovers(api, clock):
    # 기준 2026-12-04: 나쁜 자세 10초 WARNING, 20초 BAD
    cal_id = api.save_calibration(BASE, clock.now, duration_sec=30, sample_count=60)
    analyzer = Analyzer(cal_id, BASE, "continuous")
    stream(api, clock, analyzer, GOOD, 5)
    assert posture_state(api) == "good"
    stream(api, clock, analyzer, HEAD_DOWN, 15)
    assert posture_state(api) == "warning"
    stream(api, clock, analyzer, GOOD, 12)
    assert posture_state(api) == "good"


def test_moving_closer_stays_good(api, clock):
    cal_id = api.save_calibration(BASE, clock.now, duration_sec=30, sample_count=60)
    stream(api, clock, Analyzer(cal_id, BASE, "continuous"), CLOSER, 40)
    assert posture_state(api) == "good"


def test_response_tells_when_calibration_changed(api, clock):
    old_id = api.save_calibration(BASE, clock.now, duration_sec=30, sample_count=60)
    analyzer = Analyzer(old_id, BASE, "continuous")
    assert stream(api, clock, analyzer, GOOD, 1) == old_id
    clock.advance(1)
    new_id = api.save_calibration(GOOD, clock.now + timedelta(seconds=1), duration_sec=30, sample_count=60)
    assert stream(api, clock, analyzer, GOOD, 1) == new_id != old_id


def test_control_follows_dashboard_pause(api):
    assert pause_reason(api.control()) is None
    api.http.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    assert pause_reason(api.control()) == "meeting"
    api.http.post("/api/control", json={"paused": False})
    assert pause_reason(api.control()) is None


def test_control_unreachable_is_none():
    with httpx.Client(base_url="http://127.0.0.1:9", timeout=0.5) as http:  # 아무도 듣지 않는 포트
        assert ServerApi(http).control() is None


def test_paused_sample_shows_on_dashboard(api, clock):
    clock.advance(1)
    api.send(make_sample(clock.now, "interval", status="paused", pause_reason="screen_locked"))
    mode = api.http.get("/api/context/current").json()["mode"]
    assert mode["paused"] is True and mode["pause_reason"] == "screen_locked"
