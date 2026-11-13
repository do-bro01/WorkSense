"""기록 내보내기와 배속 재생 (PROJECT_GUIDE.md 12장 시연, 13장 테스트)."""

import json
from datetime import datetime, timedelta, timezone

from backend.app.clock import scaled_clock
from backend.app.database.db import Database
from backend.app.recording import export_records, load_records, plan_replay
from backend.app.schemas import PostureSampleIn, SensorReadingIn

T0 = datetime(2026, 10, 28, 5, 0, tzinfo=timezone.utc)


# ---------- 배속 시계 ----------


def test_scaled_clock_runs_faster_from_its_start():
    real = {"t": 100.0}
    clock = scaled_clock(speed=10, start=T0, monotonic=lambda: real["t"])
    assert clock() == T0
    real["t"] += 6  # 실제 6초
    assert clock() == T0 + timedelta(seconds=60)


# ---------- 내보내기 ----------


def fill(db: Database):
    for i in range(3):
        db.insert_sensor(SensorReadingIn(device_id="esp32-01", co2_ppm=800 + i), T0 + timedelta(seconds=10 * i))
        db.insert_posture(
            PostureSampleIn.model_validate(
                {"captured_at": T0 + timedelta(seconds=10 * i + 5), "status": "no_person", "camera_mode": "continuous"}
            ),
            T0 + timedelta(seconds=10 * i + 5),
        )


def test_export_writes_both_streams_in_time_order(tmp_path):
    db = Database(tmp_path / "rec.db")
    fill(db)
    out = tmp_path / "rec.jsonl"
    n = export_records(db, T0, T0 + timedelta(minutes=1), out)
    assert n == 6
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["kind"] for r in rows] == ["sensor", "posture"] * 3
    assert rows[0]["data"]["co2_ppm"] == 800
    assert "captured_at" not in rows[1]["data"], "시각은 t에만 두고 재생할 때 다시 붙인다"


def test_export_respects_time_range(tmp_path):
    db = Database(tmp_path / "rec.db")
    fill(db)
    out = tmp_path / "rec.jsonl"
    assert export_records(db, T0 + timedelta(seconds=12), T0 + timedelta(seconds=26), out) == 3


# ---------- 재생 계획 ----------


def test_plan_keeps_relative_timing_and_rewrites_posture_time(tmp_path):
    db = Database(tmp_path / "rec.db")
    fill(db)
    out = tmp_path / "rec.jsonl"
    export_records(db, T0, T0 + timedelta(minutes=1), out)

    server_start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    steps = plan_replay(load_records(out), server_start=server_start, speed=10)
    assert [s.at_real_sec for s in steps] == [0, 0.5, 1.0, 1.5, 2.0, 2.5]  # 5초 간격 → 10배속이면 0.5초
    assert steps[0].path == "/api/sensors"
    posture = steps[1]
    assert posture.path == "/api/posture"
    assert posture.payload["captured_at"] == (server_start + timedelta(seconds=5)).isoformat()


def test_export_keeps_posture_model_fields(tmp_path):
    from backend.tests.conftest import load_example

    db = Database(tmp_path / "t.db")
    s = PostureSampleIn(**load_example("posture_model.json"))
    db.insert_posture(s, s.captured_at)
    out = tmp_path / "rec.jsonl"
    export_records(db, s.captured_at - timedelta(minutes=1), s.captured_at + timedelta(minutes=1), out)
    [rec] = load_records(out)
    assert rec.data["posture_class"] == "neck_forward"
    assert rec.data["class_probs"]["neck_forward"] == 0.87
    assert rec.data["model"] == "face_shoulder"
    PostureSampleIn(captured_at=s.captured_at, **rec.data)  # 다시 보낼 수 있는 형식
