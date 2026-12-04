from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.tests.conftest import load_example


def sensor(co2=812, **kw) -> dict:
    return load_example("sensors.json") | {"co2_ppm": co2} | kw


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["stored"] == {"sensor": 0, "posture": 0, "calibration": 0}


def test_context_is_empty_before_any_data(client):
    body = client.get("/api/context/current").json()
    assert body["environment"]["co2_ppm"] is None
    assert body["environment"]["co2_state"] is None
    assert body["posture"]["state"] == "unknown"
    assert body["recommendation"] is None


def test_sensor_reading_shows_up_in_context(client):
    assert client.post("/api/sensors", json=sensor()).status_code == 202
    env = client.get("/api/context/current").json()["environment"]
    assert env["co2_ppm"] == 812
    assert env["temperature_c"] == 24.6
    assert env["updated_at"] is not None


def test_environment_state_follows_rules(client, clock):
    # 첫 값은 바로 상태가 정해지고, 바뀔 때는 config의 sustain_sec(CO2 120초)이 지나야 한다.
    client.post("/api/sensors", json=sensor(co2=700))
    assert client.get("/api/context/current").json()["environment"]["co2_state"] == "normal"

    for _ in range(40):  # 5초 간격, 200초
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1300))
    env = client.get("/api/context/current").json()["environment"]
    assert env["co2_state"] == "caution"
    assert env["temperature_state"] == "ok"
    assert env["humidity_state"] == "ok"
    assert env["light_state"] == "ok"


def test_short_spike_does_not_change_state(client, clock):
    client.post("/api/sensors", json=sensor(co2=700))
    for co2 in (1800, 1800, 700, 700):
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=co2))
    assert client.get("/api/context/current").json()["environment"]["co2_state"] == "normal"


def test_data_survives_restart_and_state_is_restored(db_path, clock):
    first = TestClient(create_app(db_path=db_path, clock=clock))
    first.post("/api/sensors", json=sensor(co2=700))
    for _ in range(40):
        clock.advance(5)
        first.post("/api/sensors", json=sensor(co2=1300))
    first.post("/api/calibration", json=load_example("calibration.json"))

    second = TestClient(create_app(db_path=db_path, clock=clock))
    body = second.get("/api/context/current").json()
    assert body["environment"]["co2_ppm"] == 1300
    assert body["environment"]["co2_state"] == "caution"
    assert second.get("/api/calibration/latest").json()["id"] == 1
    assert second.get("/api/health").json()["stored"]["sensor"] == 41


def test_environment_history_window(client, clock):
    client.post("/api/sensors", json=sensor(co2=600))
    clock.advance(30 * 60)
    client.post("/api/sensors", json=sensor(co2=900))

    recent = client.get("/api/environment/history", params={"minutes": 10}).json()
    assert [p["co2_ppm"] for p in recent] == [900]
    both = client.get("/api/environment/history", params={"minutes": 60}).json()
    assert [p["co2_ppm"] for p in both] == [600, 900]
    assert client.get("/api/environment/history", params={"minutes": 0}).status_code == 422


def test_posture_sample_is_stored_and_shown(client, clock):
    payload = load_example("posture_ok.json") | {"captured_at": clock().isoformat()}
    assert client.post("/api/posture", json=payload).status_code == 202
    body = client.get("/api/context/current").json()
    assert body["posture"]["features"]["head_top_ratio"] == 1.28
    assert body["mode"]["camera_mode"] == "continuous"
    history = client.get("/api/posture/history", params={"minutes": 5}).json()
    assert len(history) == 1
    assert history[0]["features"]["shoulder_tilt_delta_deg"] == 1.5


def test_invalid_sensor_payload_is_rejected(client):
    res = client.post("/api/sensors", json={"device_id": "esp32-01", "co2": 800})
    assert res.status_code == 422


def test_calibration_round_trip(client):
    assert client.get("/api/calibration/latest").status_code == 404
    saved = client.post("/api/calibration", json=load_example("calibration.json"))
    assert saved.status_code == 201
    assert saved.json()["id"] == 1
    res = client.get("/api/calibration/latest")
    assert res.status_code == 200
    assert res.json()["id"] == 1
    assert res.json()["baseline"]["head_top"] == 0.22


def test_posture_response_tells_latest_calibration_id(client):
    # 자세 분석 프로세스는 이 값이 자기가 쓰는 기준값 번호와 다르면 기준값을 다시 받는다.
    res = client.post("/api/posture", json=load_example("posture_ok.json"))
    assert res.json()["latest_calibration_id"] is None
    client.post("/api/calibration", json=load_example("calibration.json"))
    client.post("/api/calibration", json=load_example("calibration.json"))
    res = client.post("/api/posture", json=load_example("posture_ok.json"))
    assert res.json()["latest_calibration_id"] == 2


def test_paused_sample_fills_pause_reason(client):
    client.post("/api/posture", json=load_example("posture_paused.json"))
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] is True
    assert mode["pause_reason"] == "screen_locked"


# ---------- 자세 상태 ----------

GOOD_F = {"face_scale_ratio": 1.0, "head_top_ratio": 1.0, "head_pitch_delta_deg": 2.0}
BAD_F = {"face_scale_ratio": 1.05, "head_top_ratio": 1.30, "head_pitch_delta_deg": 14.0}


def post_posture(client, clock, features):
    payload = {"captured_at": clock().isoformat(), "status": "ok", "camera_mode": "continuous", "features": features}
    assert client.post("/api/posture", json=payload).status_code == 202


def test_posture_state_goes_warning_then_bad(client, clock):
    post_posture(client, clock, GOOD_F)
    assert client.get("/api/context/current").json()["posture"]["state"] == "good"
    for _ in range(11):  # 1초 간격 11초 (특징값 규칙상 나쁜 자세). 기준: 10초 WARNING, 20초 BAD (2026-12-04)
        clock.advance(1)
        post_posture(client, clock, BAD_F)
    posture = client.get("/api/context/current").json()["posture"]
    assert posture["state"] == "warning"
    assert posture["since"] is not None
    for _ in range(170):
        clock.advance(1)
        post_posture(client, clock, BAD_F)
    posture = client.get("/api/context/current").json()["posture"]
    assert posture["state"] == "bad"
    assert 2.9 <= posture["bad_minutes"] <= 3.1


def test_posture_becomes_unknown_when_samples_stop(client, clock):
    post_posture(client, clock, GOOD_F)
    clock.advance(60)
    assert client.get("/api/context/current").json()["posture"]["state"] == "good"
    clock.advance(40)  # 마지막 샘플 후 100초 > stale_sec 90
    posture = client.get("/api/context/current").json()["posture"]
    assert posture["state"] == "unknown"
    assert posture["since"] is None


def test_posture_state_restored_after_restart(db_path, clock):
    first = TestClient(create_app(db_path=db_path, clock=clock))
    post_posture(first, clock, GOOD_F)
    for _ in range(15):  # 10초 WARNING ~ 20초 BAD 사이
        clock.advance(1)
        post_posture(first, clock, BAD_F)
    second = TestClient(create_app(db_path=db_path, clock=clock))
    assert second.get("/api/context/current").json()["posture"]["state"] == "warning"


# ---------- 작업 세션 ----------


def post_absent(client, clock):
    payload = {"captured_at": clock().isoformat(), "status": "no_person", "camera_mode": "continuous"}
    assert client.post("/api/posture", json=payload).status_code == 202


def sit(client, clock, seconds, step=5, features=GOOD_F):
    for _ in range(int(seconds // step)):
        clock.advance(step)
        post_posture(client, clock, features)


def away(client, clock, seconds, step=5):
    for _ in range(int(seconds // step)):
        clock.advance(step)
        post_absent(client, clock)


def test_session_appears_in_context(client, clock):
    post_posture(client, clock, GOOD_F)
    sit(client, clock, 600)
    session = client.get("/api/context/current").json()["session"]
    assert session["active"] is True
    assert session["work_minutes"] == 10
    assert session["sitting_minutes"] == 10
    assert session["on_break"] is False


def test_break_resets_sitting_time(client, clock):
    post_posture(client, clock, GOOD_F)
    sit(client, clock, 600)
    away(client, clock, 300)
    assert client.get("/api/context/current").json()["session"]["on_break"] is True
    sit(client, clock, 300)
    session = client.get("/api/context/current").json()["session"]
    assert session["break_count"] == 1
    assert session["sitting_minutes"] == 4.9  # 돌아온 첫 샘플(휴식 끝 5초 뒤)부터 센다


def test_finished_session_is_saved_with_sensor_stats(client, clock):
    client.post("/api/sensors", json=sensor(co2=800))
    post_posture(client, clock, GOOD_F)
    for co2 in (900, 1000):
        sit(client, clock, 300)
        client.post("/api/sensors", json=sensor(co2=co2))
    clock.advance(1900)  # 샘플 없이 30분 넘게 지남
    assert client.get("/api/context/current").json()["session"]["active"] is False
    sessions = client.get("/api/sessions").json()
    assert len(sessions) == 1
    assert sessions[0]["work_minutes"] == 10
    assert sessions[0]["avg_co2_ppm"] == 900
    assert sessions[0]["max_co2_ppm"] == 1000


def test_long_session_survives_restart_without_duplicates(db_path, clock):
    first = TestClient(create_app(db_path=db_path, clock=clock))
    post_posture(first, clock, GOOD_F)
    sit(first, clock, 45 * 60, step=10)  # 45분: 환경 재생 범위(30분)보다 길다
    second = TestClient(create_app(db_path=db_path, clock=clock))
    session = second.get("/api/context/current").json()["session"]
    assert session["active"] is True
    assert session["work_minutes"] == 45

    away(second, clock, 1900, step=30)  # 30분 넘게 자리 비움 → 세션 종료
    assert len(second.get("/api/sessions").json()) == 1
    third = TestClient(create_app(db_path=db_path, clock=clock))  # 재생 중 같은 세션이 다시 끝나도
    assert len(third.get("/api/sessions").json()) == 1


# ---------- Context Engine ----------


def test_figure2_scenario_gives_one_combined_action(client, clock):
    # 기획서 그림 2: 자세가 나빠지고 CO2가 오르면 경고 2개 대신 행동 1개
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    for _ in range(60):  # 5초 간격 5분
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, BAD_F)
    clock.advance(1)
    body = client.get("/api/context/current").json()

    types = {i["type"] for i in body["issues"]}
    assert {"posture", "co2"} <= types
    rec = body["recommendation"]
    assert rec["action"] == "take_break_and_ventilate"
    assert rec["message"] == "지금 일어나서 창문을 열고 5분 쉬세요."
    assert any("CO2" in r for r in rec["reasons"])
    # 권고는 대시보드 조회가 아니라 데이터가 들어올 때 이미 만들어졌다
    assert rec["issued_at"] < body["generated_at"]


def test_no_recommendation_while_paused(client, clock):
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    for _ in range(60):
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        payload = {"captured_at": clock().isoformat(), "status": "paused", "camera_mode": "continuous",
                   "pause_reason": "meeting"}
        client.post("/api/posture", json=payload)
    body = client.get("/api/context/current").json()
    assert body["mode"]["paused"] is True
    assert body["recommendation"] is None
    assert any(i["type"] == "co2" for i in body["issues"]), "문제 목록은 보여주되 권고는 보류한다"


# ---------- 개입 로그 ----------


def make_figure2(client, clock):
    """자세 악화 + CO2 상승으로 '일어나서 환기하기' 권고가 나올 때까지 진행한다."""
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    for _ in range(60):
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, BAD_F)
    log = client.get("/api/interventions").json()
    assert len(log) == 1 and log[0]["action"] == "take_break_and_ventilate"
    assert log[0]["outcome"] == "pending"
    return log[0]


def test_taking_a_break_marks_intervention_followed(client, clock):
    make_figure2(client, clock)
    away(client, clock, 180)  # 3분 자리 비움 → 휴식
    log = client.get("/api/interventions").json()
    assert log[0]["outcome"] == "followed"


def test_staying_put_marks_intervention_ignored_and_is_summarized(client, clock):
    make_figure2(client, clock)
    for _ in range(132):  # 11분 그대로
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, BAD_F)
    log = client.get("/api/interventions").json()
    assert log[-1]["outcome"] == "ignored"  # 가장 오래된 첫 권고
    summary = client.get("/api/interventions/summary").json()
    assert summary["overall"]["ignored"] >= 1
    assert summary["by_action"]["take_break_and_ventilate"]["total"] == summary["overall"]["total"]


def test_restart_keeps_cooldown_and_pending_interventions(db_path, clock):
    first = TestClient(create_app(db_path=db_path, clock=clock))
    make_figure2(first, clock)
    clock.advance(5)
    second = TestClient(create_app(db_path=db_path, clock=clock))
    for _ in range(12):  # 재시작 후 1분 동안 같은 상황이 이어져도
        clock.advance(5)
        second.post("/api/sensors", json=sensor(co2=1700))
        post_posture(second, clock, BAD_F)
    log = second.get("/api/interventions").json()
    assert len(log) == 1, "쿨다운이 복원돼 같은 권고를 다시 내지 않는다"
    away(second, clock, 180)
    assert second.get("/api/interventions").json()[0]["outcome"] == "followed", "판단 중이던 권고도 이어서 판단한다"


# ---------- 연결 상태 ----------


def test_connections_start_disconnected(client):
    c = client.get("/api/context/current").json()["connections"]
    assert c["sensor"] == {"connected": False, "last_seen": None}
    assert c["camera"] == {"connected": False, "last_seen": None}


def test_sensor_connection_goes_stale_after_60_seconds(client, clock):
    client.post("/api/sensors", json=sensor())
    assert client.get("/api/context/current").json()["connections"]["sensor"]["connected"] is True
    clock.advance(61)
    c = client.get("/api/context/current").json()["connections"]["sensor"]
    assert c["connected"] is False
    assert c["last_seen"] is not None, "끊겨도 마지막 수신 시각은 보여준다"


def test_camera_connection_follows_posture_samples(client, clock):
    post_posture(client, clock, GOOD_F)
    assert client.get("/api/context/current").json()["connections"]["camera"]["connected"] is True
    clock.advance(5)
    payload = {"captured_at": clock().isoformat(), "status": "camera_unavailable", "camera_mode": "interval"}
    client.post("/api/posture", json=payload)
    assert client.get("/api/context/current").json()["connections"]["camera"]["connected"] is False
    clock.advance(5)
    post_posture(client, clock, GOOD_F)
    clock.advance(91)
    assert client.get("/api/context/current").json()["connections"]["camera"]["connected"] is False


def test_stale_sensor_data_is_not_used_for_states_or_recommendations(client, clock):
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    for _ in range(60):  # CO2 높음 + 자세 나쁨 5분
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, BAD_F)
    assert client.get("/api/context/current").json()["environment"]["co2_state"] == "ventilate"

    for _ in range(80):  # 센서가 끊긴 채 자세 데이터만 400초
        clock.advance(5)
        post_posture(client, clock, BAD_F)
    body = client.get("/api/context/current").json()
    assert body["connections"]["sensor"]["connected"] is False
    assert body["environment"]["co2_state"] is None, "오래된 값으로 상태를 보여주지 않는다"
    assert body["environment"]["co2_ppm"] == 1700, "마지막 값은 참고로 남긴다"
    assert all(i["type"] not in ("co2", "temperature", "humidity", "light") for i in body["issues"])
    rec = body["recommendation"]
    assert rec is None or rec["action"] not in ("take_break_and_ventilate", "ventilate")


def test_metric_without_values_for_60s_loses_its_state(client, clock):
    # 센서는 살아 있는데 CO2만 비어 오는 경우 (ESP32를 다시 켜서 예열 중, CO2 센서 읽기 실패)
    post_posture(client, clock, GOOD_F)
    for _ in range(12):
        clock.advance(5)
        client.post("/api/sensors", json=sensor(co2=1700))
        post_posture(client, clock, GOOD_F)
    assert client.get("/api/context/current").json()["environment"]["co2_state"] is not None

    clock.advance(10)
    client.post("/api/sensors", json=sensor(co2=None))  # 한 번 빠진 것은 상태를 유지한다
    assert client.get("/api/context/current").json()["environment"]["co2_state"] is not None

    for _ in range(7):  # CO2만 70초 동안 비어 온다
        clock.advance(10)
        client.post("/api/sensors", json=sensor(co2=None))
        post_posture(client, clock, GOOD_F)
    body = client.get("/api/context/current").json()
    assert body["connections"]["sensor"]["connected"] is True
    assert body["environment"]["co2_state"] is None, "오래된 CO2 상태를 보여주지 않는다"
    assert body["environment"]["temperature_state"] == "ok", "값이 오는 지표는 그대로"
    assert all(i["type"] != "co2" for i in body["issues"])

