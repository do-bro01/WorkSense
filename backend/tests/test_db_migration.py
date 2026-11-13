"""형식 v1.0(얼굴 기준 특징값) 이전에 만든 DB를 열 때 (docs/데이터형식.md 변경 이력)."""

import sqlite3
from datetime import datetime, timezone

from backend.app.database.db import Database
from backend.app.schemas import CalibrationIn
from backend.tests.conftest import load_example

OLD_SCHEMA = """
CREATE TABLE posture_readings (
    id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL, received_at TEXT NOT NULL, status TEXT NOT NULL,
    camera_mode TEXT NOT NULL, face_scale_ratio REAL, neck_ratio REAL, head_pitch_delta_deg REAL,
    shoulder_height_ratio REAL, shoulder_tilt_delta_deg REAL, bad_prob REAL, label TEXT, pause_reason TEXT,
    calibration_id INTEGER
);
CREATE TABLE calibrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at TEXT NOT NULL, captured_at TEXT NOT NULL,
    duration_sec REAL NOT NULL, sample_count INTEGER NOT NULL, face_scale REAL NOT NULL, neck REAL NOT NULL,
    head_pitch_deg REAL NOT NULL, shoulder_height REAL, shoulder_tilt_deg REAL
);
INSERT INTO posture_readings (captured_at, received_at, status, camera_mode, face_scale_ratio, neck_ratio, head_pitch_delta_deg)
VALUES ('2026-11-01T05:00:00+00:00', '2026-11-01T05:00:00+00:00', 'ok', 'continuous', 1.0, 1.0, 2.0);
INSERT INTO posture_readings (captured_at, received_at, status, camera_mode)
VALUES ('2026-11-01T05:00:01+00:00', '2026-11-01T05:00:01+00:00', 'no_person', 'continuous');
INSERT INTO calibrations (saved_at, captured_at, duration_sec, sample_count, face_scale, neck, head_pitch_deg)
VALUES ('2026-11-01T04:00:00+00:00', '2026-11-01T04:00:00+00:00', 30, 45, 0.41, 0.59, 4.0);
INSERT INTO calibrations (saved_at, captured_at, duration_sec, sample_count, face_scale, neck, head_pitch_deg)
VALUES ('2026-11-01T04:30:00+00:00', '2026-11-01T04:30:00+00:00', 30, 45, 0.42, 0.60, 4.1);
"""


def make_old_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.commit()
    conn.close()


def test_old_posture_rows_without_head_top_are_skipped(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    db = Database(path)
    rows = db.postures_since(datetime(2026, 11, 1, tzinfo=timezone.utc))
    # 예전 ok 샘플은 이마 높이가 없어 지금 규칙으로 판단할 수 없으므로 읽지 않는다. no_person은 그대로
    assert [r.status.value for r in rows] == ["no_person"]


def test_old_calibrations_are_kept_aside_and_new_ids_continue(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    db = Database(path)
    assert db.latest_calibration() is None, "이마 높이 기준이 없는 예전 calibration은 쓰지 않는다"
    new_id = db.insert_calibration(CalibrationIn.model_validate(load_example("calibration.json")), datetime.now(timezone.utc))
    assert new_id == 3, "예전 번호와 겹치지 않게 이어서 매긴다"
    db.close()
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM calibrations_v1").fetchone()[0] == 2, "예전 기록은 지우지 않는다"


def test_opening_twice_is_harmless(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    Database(path).close()
    Database(path).close()


def test_migration_adds_posture_model_columns(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    Database(path).close()
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(posture_readings)")}
    assert {"posture_class", "class_probs", "model"} <= cols
    db = Database(path)  # 두 번 열어도 괜찮다
    rows = db.postures_since(datetime(2026, 11, 1, tzinfo=timezone.utc))
    assert rows[0].posture_class is None
