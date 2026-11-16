"""SQLite 저장소. 라이브러리 없이 표준 sqlite3를 쓴다.

시각은 UTC ISO 8601 문자열로 저장한다. FastAPI의 동기 엔드포인트는 여러 스레드에서 실행되므로
연결 하나를 공유하고 잠금으로 한 번에 하나씩만 쓴다.
"""

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from backend.app.analysis.intervention import Baseline, PendingIntervention
from backend.app.analysis.session import FinishedSession
from backend.app.schemas import (
    CalibrationBaseline,
    CalibrationIn,
    CalibrationOut,
    InterventionRecord,
    InterventionSummary,
    OutcomeCounts,
    PostureFeatures,
    PostureSampleIn,
    Recommendation,
    SensorReadingIn,
    SessionRecord,
)

# 표는 세 덩어리로 만든다. calibrations는 예전 DB를 고친 뒤에 만들어야 해서 따로 둔다 (_migrate_face_features)
SCHEMA = """
CREATE TABLE IF NOT EXISTS sensor_readings (
    id INTEGER PRIMARY KEY,
    received_at TEXT NOT NULL,
    device_id TEXT NOT NULL,
    co2_ppm INTEGER,
    temperature_c REAL,
    humidity_pct REAL,
    illuminance_lux REAL,
    uptime_ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_sensor_received_at ON sensor_readings (received_at);

CREATE TABLE IF NOT EXISTS posture_readings (
    id INTEGER PRIMARY KEY,
    captured_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    status TEXT NOT NULL,
    camera_mode TEXT NOT NULL,
    face_scale_ratio REAL,
    neck_ratio REAL,
    head_pitch_delta_deg REAL,
    shoulder_height_ratio REAL,
    shoulder_tilt_delta_deg REAL,
    bad_prob REAL,
    label TEXT,
    pause_reason TEXT,
    calibration_id INTEGER,
    head_top_ratio REAL,
    posture_class TEXT,
    class_probs TEXT,
    model TEXT
);
CREATE INDEX IF NOT EXISTS idx_posture_captured_at ON posture_readings (captured_at);

"""

CALIBRATIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS calibrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    saved_at TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    sample_count INTEGER NOT NULL,
    face_scale REAL NOT NULL,
    head_top REAL NOT NULL,
    head_pitch_deg REAL NOT NULL,
    neck REAL,
    shoulder_height REAL,
    shoulder_tilt_deg REAL
);
"""

SCHEMA_REST = """

CREATE TABLE IF NOT EXISTS work_sessions (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL UNIQUE,
    ended_at TEXT NOT NULL,
    work_minutes REAL NOT NULL,
    break_count INTEGER NOT NULL,
    warning_posture_minutes REAL NOT NULL,
    bad_posture_minutes REAL NOT NULL,
    bad_sample_minutes REAL NOT NULL,
    avg_co2_ppm REAL,
    max_co2_ppm INTEGER,
    avg_temperature_c REAL
);

CREATE TABLE IF NOT EXISTS interventions (
    id INTEGER PRIMARY KEY,
    issued_at TEXT NOT NULL,
    action TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    message TEXT NOT NULL,
    reasons TEXT NOT NULL,
    baseline_break_count INTEGER NOT NULL,
    baseline_co2_ppm INTEGER,
    outcome TEXT NOT NULL,
    outcome_at TEXT,
    notify_mode TEXT NOT NULL DEFAULT 'combined',
    inappropriate INTEGER NOT NULL DEFAULT 0,
    feedback_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_interventions_issued_at ON interventions (issued_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notify_mode_changes (
    id INTEGER PRIMARY KEY,
    changed_at TEXT NOT NULL,
    mode TEXT NOT NULL
);
"""

FEATURE_COLUMNS = (
    "face_scale_ratio",
    "head_top_ratio",
    "neck_ratio",
    "head_pitch_delta_deg",
    "shoulder_height_ratio",
    "shoulder_tilt_delta_deg",
)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _merge_legacy_slouch(posture_class: str | None, class_probs: dict | None) -> tuple[str | None, dict | None]:
    """형식 v1.3 기록의 slouch(상체 숙이기)를 neck_forward로 합쳐 읽는다 (v1.4에서 자세 4가지로 줄임)."""
    if posture_class == "slouch":
        posture_class = "neck_forward"
    if class_probs and "slouch" in class_probs:
        class_probs = dict(class_probs)
        class_probs["neck_forward"] = class_probs.get("neck_forward", 0.0) + class_probs.pop("slouch")
    return posture_class, class_probs


class Database:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            if str(path) != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.executescript(SCHEMA)
            self._migrate_face_features()
            self._conn.executescript(CALIBRATIONS_SCHEMA + SCHEMA_REST)
            self._migrate_evaluation_columns()
            self._conn.commit()

    def _migrate_evaluation_columns(self) -> None:
        """평가용 열(알림 방식, 부적절 표시)이 없는 예전 개입 로그에 열을 붙인다. 예전 권고는 묶은 알림이다."""
        have = {r["name"] for r in self._conn.execute("PRAGMA table_info(interventions)")}
        for name, ddl in (
            ("notify_mode", "TEXT NOT NULL DEFAULT 'combined'"),
            ("inappropriate", "INTEGER NOT NULL DEFAULT 0"),
            ("feedback_at", "TEXT"),
            ("user_response", "TEXT"),  # 대시보드 반응 버튼 (했습니다 / 10분 뒤에)
            ("user_response_at", "TEXT"),
        ):
            if name not in have:
                self._conn.execute(f"ALTER TABLE interventions ADD COLUMN {name} {ddl}")

    def _migrate_face_features(self) -> None:
        """형식 v1.0(얼굴 기준 특징값) 이전에 만든 DB를 고친다. 이미 고쳤으면 아무것도 하지 않는다.

        - 자세 기록: head_top_ratio 열을 붙인다. 예전 ok 샘플은 이 값이 없어 읽을 때 건너뛴다.
        - calibration: 이마 높이 기준이 없어 쓸 수 없다. 지우지 않고 calibrations_v1로 이름만 바꿔 두고,
          새 표의 번호는 예전 번호 뒤에서 이어 간다.
        """
        def columns(table: str) -> set[str]:
            return {r["name"] for r in self._conn.execute(f"PRAGMA table_info({table})")}

        if "head_top_ratio" not in columns("posture_readings"):
            self._conn.execute("ALTER TABLE posture_readings ADD COLUMN head_top_ratio REAL")
        # 형식 v1.3: 자세 모델 결과. 서버를 다시 켤 때 아래 보기 시간과 나쁜 자세 종류를 복원하는 데 쓴다
        have = columns("posture_readings")
        for name in ("posture_class", "class_probs", "model"):
            if name not in have:
                self._conn.execute(f"ALTER TABLE posture_readings ADD COLUMN {name} TEXT")
        old = columns("calibrations")
        if old and "head_top" not in old:
            last_id = self._conn.execute("SELECT MAX(id) FROM calibrations").fetchone()[0]
            self._conn.execute("ALTER TABLE calibrations RENAME TO calibrations_v1")
            self._conn.executescript(CALIBRATIONS_SCHEMA)
            if last_id:
                self._conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('calibrations', ?)", (last_id,))

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def _write(self, sql: str, params: tuple) -> int:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur.lastrowid

    def count(self, table: str) -> int:
        if table not in ("sensor_readings", "posture_readings", "calibrations", "work_sessions", "interventions"):
            raise ValueError(table)
        return self._query(f"SELECT COUNT(*) FROM {table}")[0][0]

    # ---------- 센서 ----------

    def insert_sensor(self, reading: SensorReadingIn, received_at: datetime) -> None:
        self._write(
            "INSERT INTO sensor_readings (received_at, device_id, co2_ppm, temperature_c, humidity_pct,"
            " illuminance_lux, uptime_ms) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                _iso(received_at),
                reading.device_id,
                reading.co2_ppm,
                reading.temperature_c,
                reading.humidity_pct,
                reading.illuminance_lux,
                reading.uptime_ms,
            ),
        )

    def _sensor_row(self, row: sqlite3.Row) -> tuple[datetime, SensorReadingIn]:
        reading = SensorReadingIn(
            device_id=row["device_id"],
            co2_ppm=row["co2_ppm"],
            temperature_c=row["temperature_c"],
            humidity_pct=row["humidity_pct"],
            illuminance_lux=row["illuminance_lux"],
            uptime_ms=row["uptime_ms"],
        )
        return _dt(row["received_at"]), reading

    def latest_sensor(self) -> tuple[datetime, SensorReadingIn] | None:
        rows = self._query("SELECT * FROM sensor_readings ORDER BY received_at DESC, id DESC LIMIT 1")
        return self._sensor_row(rows[0]) if rows else None

    def sensors_since(self, since: datetime) -> list[tuple[datetime, SensorReadingIn]]:
        rows = self._query(
            "SELECT * FROM sensor_readings WHERE received_at >= ? ORDER BY received_at, id", (_iso(since),)
        )
        return [self._sensor_row(r) for r in rows]

    def sensors_between(self, start: datetime, end: datetime) -> list[tuple[datetime, SensorReadingIn]]:
        rows = self._query(
            "SELECT * FROM sensor_readings WHERE received_at >= ? AND received_at <= ? ORDER BY received_at, id",
            (_iso(start), _iso(end)),
        )
        return [self._sensor_row(r) for r in rows]

    # ---------- 자세 ----------

    def insert_posture(self, sample: PostureSampleIn, received_at: datetime) -> None:
        f = sample.features
        self._write(
            "INSERT INTO posture_readings (captured_at, received_at, status, camera_mode, "
            + ", ".join(FEATURE_COLUMNS)
            + ", bad_prob, label, pause_reason, calibration_id, posture_class, class_probs, model) VALUES ("
            + ", ".join("?" * (len(FEATURE_COLUMNS) + 11))
            + ")",
            (
                _iso(sample.captured_at),
                _iso(received_at),
                sample.status.value,
                sample.camera_mode.value,
                *(getattr(f, c) if f else None for c in FEATURE_COLUMNS),
                sample.bad_prob,
                sample.label.value if sample.label else None,
                sample.pause_reason.value if sample.pause_reason else None,
                sample.calibration_id,
                sample.posture_class.value if sample.posture_class else None,
                json.dumps({k.value: v for k, v in sample.class_probs.items()}) if sample.class_probs else None,
                sample.model.value if sample.model else None,
            ),
        )

    def _posture_row(self, row: sqlite3.Row) -> PostureSampleIn | None:
        posture_class, class_probs = _merge_legacy_slouch(
            row["posture_class"], json.loads(row["class_probs"]) if row["class_probs"] else None
        )
        features = None
        if row["face_scale_ratio"] is not None:
            if row["head_top_ratio"] is None:
                return None  # 형식 v1.0 이전 샘플 (이마 높이 없음)
            features = PostureFeatures(**{c: row[c] for c in FEATURE_COLUMNS})
        return PostureSampleIn(
            captured_at=_dt(row["captured_at"]),
            status=row["status"],
            camera_mode=row["camera_mode"],
            features=features,
            bad_prob=row["bad_prob"],
            label=row["label"],
            pause_reason=row["pause_reason"],
            calibration_id=row["calibration_id"],
            posture_class=posture_class,
            class_probs=class_probs,
            model=row["model"],
        )

    def postures_between(self, start: datetime, end: datetime) -> list[PostureSampleIn]:
        rows = self._query(
            "SELECT * FROM posture_readings WHERE captured_at >= ? AND captured_at <= ? ORDER BY captured_at, id",
            (_iso(start), _iso(end)),
        )
        return [p for p in map(self._posture_row, rows) if p is not None]

    def latest_posture(self) -> PostureSampleIn | None:
        # 형식 v1.0 이전 샘플은 건너뛰고 가장 최근의 읽을 수 있는 샘플
        rows = self._query("SELECT * FROM posture_readings ORDER BY captured_at DESC, id DESC LIMIT 20")
        return next((p for p in map(self._posture_row, rows) if p is not None), None)

    def postures_since(self, since: datetime) -> list[PostureSampleIn]:
        rows = self._query(
            "SELECT * FROM posture_readings WHERE captured_at >= ? ORDER BY captured_at, id", (_iso(since),)
        )
        return [p for p in map(self._posture_row, rows) if p is not None]

    # ---------- calibration ----------

    def insert_calibration(self, cal: CalibrationIn, saved_at: datetime) -> int:
        b = cal.baseline
        return self._write(
            "INSERT INTO calibrations (saved_at, captured_at, duration_sec, sample_count, face_scale, head_top,"
            " head_pitch_deg, neck, shoulder_height, shoulder_tilt_deg) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                _iso(saved_at),
                _iso(cal.captured_at),
                cal.duration_sec,
                cal.sample_count,
                b.face_scale,
                b.head_top,
                b.head_pitch_deg,
                b.neck,
                b.shoulder_height,
                b.shoulder_tilt_deg,
            ),
        )

    def latest_calibration(self) -> CalibrationOut | None:
        rows = self._query("SELECT * FROM calibrations ORDER BY id DESC LIMIT 1")
        if not rows:
            return None
        r = rows[0]
        return CalibrationOut(
            id=r["id"],
            captured_at=_dt(r["captured_at"]),
            duration_sec=r["duration_sec"],
            sample_count=r["sample_count"],
            baseline=CalibrationBaseline(
                face_scale=r["face_scale"],
                head_top=r["head_top"],
                head_pitch_deg=r["head_pitch_deg"],
                neck=r["neck"],
                shoulder_height=r["shoulder_height"],
                shoulder_tilt_deg=r["shoulder_tilt_deg"],
            ),
        )

    # ---------- 작업 세션 ----------

    def sensor_stats(self, start: datetime, end: datetime) -> dict:
        """기간 안의 평균·최대 CO2와 평균 온도. 값이 없으면 None."""
        row = self._query(
            "SELECT AVG(co2_ppm), MAX(co2_ppm), AVG(temperature_c) FROM sensor_readings"
            " WHERE received_at >= ? AND received_at <= ?",
            (_iso(start), _iso(end)),
        )[0]
        avg_co2, max_co2, avg_temp = row
        return {
            "avg_co2_ppm": round(avg_co2) if avg_co2 is not None else None,
            "max_co2_ppm": max_co2,
            "avg_temperature_c": round(avg_temp, 1) if avg_temp is not None else None,
        }

    def insert_session(self, done: FinishedSession) -> None:
        """끝난 세션을 저장한다. 같은 시작 시각의 세션이 이미 있으면 무시한다 (재시작 복원 중 중복 방지)."""
        stats = self.sensor_stats(done.started_at, done.ended_at)
        self._write(
            "INSERT OR IGNORE INTO work_sessions (started_at, ended_at, work_minutes, break_count,"
            " warning_posture_minutes, bad_posture_minutes, bad_sample_minutes, avg_co2_ppm, max_co2_ppm,"
            " avg_temperature_c) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                _iso(done.started_at),
                _iso(done.ended_at),
                done.work_minutes,
                done.break_count,
                done.warning_posture_minutes,
                done.bad_posture_minutes,
                done.bad_sample_minutes,
                stats["avg_co2_ppm"],
                stats["max_co2_ppm"],
                stats["avg_temperature_c"],
            ),
        )

    def recent_sessions(self, limit: int) -> list[SessionRecord]:
        rows = self._query("SELECT * FROM work_sessions ORDER BY started_at DESC LIMIT ?", (limit,))
        return [
            SessionRecord(
                id=r["id"],
                started_at=_dt(r["started_at"]),
                ended_at=_dt(r["ended_at"]),
                work_minutes=r["work_minutes"],
                break_count=r["break_count"],
                warning_posture_minutes=r["warning_posture_minutes"],
                bad_posture_minutes=r["bad_posture_minutes"],
                bad_sample_minutes=r["bad_sample_minutes"],
                avg_co2_ppm=r["avg_co2_ppm"],
                max_co2_ppm=r["max_co2_ppm"],
                avg_temperature_c=r["avg_temperature_c"],
            )
            for r in rows
        ]

    # ---------- 개입 로그 ----------

    def insert_intervention(self, rec: Recommendation, rule_id: str, baseline: Baseline, notify_mode: str = "combined") -> int:
        return self._write(
            "INSERT INTO interventions (issued_at, action, rule_id, message, reasons, baseline_break_count,"
            " baseline_co2_ppm, outcome, notify_mode) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                _iso(rec.issued_at),
                rec.action,
                rule_id,
                rec.message,
                json.dumps(rec.reasons, ensure_ascii=False),
                baseline.break_count,
                baseline.co2_ppm,
                notify_mode,
            ),
        )

    def set_intervention_feedback(self, intervention_id: int, inappropriate: bool, at: datetime) -> bool:
        """부적절한 알림 표시. 그 권고가 없으면 False."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE interventions SET inappropriate = ?, feedback_at = ? WHERE id = ?",
                (int(inappropriate), _iso(at), intervention_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def set_intervention_response(self, intervention_id: int, response: str, at: datetime) -> bool:
        """반응 버튼(했습니다 / 10분 뒤에). 그 권고가 없으면 False. 자동 판단(outcome)은 따로 남는다."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE interventions SET user_response = ?, user_response_at = ? WHERE id = ?",
                (response, _iso(at), intervention_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def get_intervention(self, intervention_id: int) -> InterventionRecord | None:
        rows = self._query("SELECT * FROM interventions WHERE id = ?", (intervention_id,))
        return self._intervention_row(rows[0]) if rows else None

    # ---------- 설정 화면 ----------

    def load_settings(self) -> tuple[dict, datetime] | None:
        rows = self._query("SELECT value, updated_at FROM settings WHERE key = 'settings'")
        return (json.loads(rows[0]["value"]), _dt(rows[0]["updated_at"])) if rows else None

    def save_settings(self, value: dict, at: datetime) -> None:
        self._write(
            "INSERT INTO settings (key, value, updated_at) VALUES ('settings', ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (json.dumps(value), _iso(at)),
        )

    # ---------- 알림 방식 (평가) ----------

    def set_notify_mode(self, mode: str, at: datetime) -> None:
        self._write("INSERT INTO notify_mode_changes (changed_at, mode) VALUES (?, ?)", (_iso(at), mode))

    def notify_mode_changes(self) -> list[tuple[datetime, str]]:
        """알림 방식을 바꾼 기록, 오래된 순."""
        rows = self._query("SELECT changed_at, mode FROM notify_mode_changes ORDER BY changed_at, id")
        return [(_dt(r["changed_at"]), r["mode"]) for r in rows]

    def set_intervention_outcome(self, intervention_id: int, outcome: str, at: datetime) -> None:
        self._write(
            "UPDATE interventions SET outcome = ?, outcome_at = ? WHERE id = ? AND outcome = 'pending'",
            (outcome, _iso(at), intervention_id),
        )

    def pending_interventions(self) -> list[PendingIntervention]:
        rows = self._query("SELECT * FROM interventions WHERE outcome = 'pending' ORDER BY issued_at, id")
        return [
            PendingIntervention(
                id=r["id"],
                action=r["action"],
                issued_at=_dt(r["issued_at"]),
                baseline=Baseline(break_count=r["baseline_break_count"], co2_ppm=r["baseline_co2_ppm"]),
            )
            for r in rows
        ]

    def last_issued(self) -> tuple[dict[str, datetime], datetime | None]:
        """권고별 마지막 시각과 전체 마지막 시각. 서버 재시작 시 쿨다운 복원에 쓴다."""
        rows = self._query("SELECT action, MAX(issued_at) AS last FROM interventions GROUP BY action")
        by_action = {r["action"]: _dt(r["last"]) for r in rows}
        return by_action, max(by_action.values(), default=None)

    def decided_outcomes(self, limit: int = 500) -> list[tuple[str, str, str | None]]:
        """판단이 끝난 (권고, 결과, 반응 버튼)을 오래된 순으로. 연속 무시 횟수 복원에 쓴다."""
        rows = self._query(
            "SELECT action, outcome, user_response FROM (SELECT action, outcome, user_response, issued_at, id FROM interventions"
            " WHERE outcome != 'pending' ORDER BY issued_at DESC, id DESC LIMIT ?) ORDER BY issued_at, id",
            (limit,),
        )
        return [(r["action"], r["outcome"], r["user_response"]) for r in rows]

    def user_responses(self, ids: list[int]) -> dict[int, str]:
        if not ids:
            return {}
        rows = self._query(
            f"SELECT id, user_response FROM interventions WHERE user_response IS NOT NULL AND id IN ({','.join('?' * len(ids))})",
            tuple(ids),
        )
        return {r["id"]: r["user_response"] for r in rows}

    @staticmethod
    def _intervention_row(r: sqlite3.Row) -> InterventionRecord:
        return InterventionRecord(
            id=r["id"],
            issued_at=_dt(r["issued_at"]),
            action=r["action"],
            rule_id=r["rule_id"],
            message=r["message"],
            reasons=json.loads(r["reasons"]),
            outcome=r["outcome"],
            outcome_at=_dt(r["outcome_at"]) if r["outcome_at"] else None,
            notify_mode=r["notify_mode"],
            inappropriate=bool(r["inappropriate"]),
            user_response=r["user_response"],
            user_response_at=_dt(r["user_response_at"]) if r["user_response_at"] else None,
        )

    def recent_interventions(self, limit: int) -> list[InterventionRecord]:
        rows = self._query("SELECT * FROM interventions ORDER BY issued_at DESC, id DESC LIMIT ?", (limit,))
        return [self._intervention_row(r) for r in rows]

    def interventions_between(self, start: datetime, end: datetime) -> list[InterventionRecord]:
        rows = self._query(
            "SELECT * FROM interventions WHERE issued_at >= ? AND issued_at <= ? ORDER BY issued_at, id",
            (_iso(start), _iso(end)),
        )
        return [self._intervention_row(r) for r in rows]

    def intervention_summary(self, since: datetime | None) -> InterventionSummary:
        where, params = ("WHERE issued_at >= ?", (_iso(since),)) if since else ("", ())
        rows = self._query(
            "SELECT action, notify_mode, outcome, SUM(inappropriate) AS bad, COUNT(*) AS n"
            f" FROM interventions {where} GROUP BY action, notify_mode, outcome",
            params,
        )
        overall, by_action, by_mode = OutcomeCounts(), {}, {}
        for r in rows:
            for target in (overall, by_action.setdefault(r["action"], OutcomeCounts()), by_mode.setdefault(r["notify_mode"], OutcomeCounts())):
                target.total += r["n"]
                target.inappropriate += r["bad"]
                setattr(target, r["outcome"], getattr(target, r["outcome"]) + r["n"])
        return InterventionSummary(since=since, overall=overall, by_action=by_action, by_mode=by_mode)
