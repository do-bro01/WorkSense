"""기록 내보내기와 배속 재생 계획.

기록 파일은 한 줄에 하나씩 JSON이다 (JSONL).
    {"kind": "sensor",  "t": "<서버 수신 시각>", "data": {SensorReadingIn}}
    {"kind": "posture", "t": "<captured_at>",    "data": {PostureSampleIn에서 captured_at을 뺀 것}}
시각은 t에만 두고, 재생할 때 재생 서버의 시각으로 다시 붙인다.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from backend.app.database.db import Database


@dataclass(frozen=True)
class Record:
    kind: str  # "sensor" | "posture"
    t: datetime
    data: dict


@dataclass(frozen=True)
class ReplayStep:
    at_real_sec: float  # 재생 시작 후 몇 초(실제 시간)에 보낼지
    path: str
    payload: dict


def export_records(db: Database, start: datetime, end: datetime, out: Path) -> int:
    """start~end 사이의 센서·자세 기록을 시간 순서로 out에 쓴다. 쓴 줄 수를 돌려준다."""
    records = [
        Record("sensor", t, r.model_dump(mode="json", exclude_none=True)) for t, r in db.sensors_between(start, end)
    ]
    records += [
        Record("posture", s.captured_at, s.model_dump(mode="json", exclude={"captured_at"}, exclude_none=True))
        for s in db.postures_between(start, end)
    ]
    records.sort(key=lambda r: (r.t, r.kind != "sensor"))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps({"kind": r.kind, "t": r.t.isoformat(), "data": r.data}, ensure_ascii=False) + "\n")
    return len(records)


def load_records(path: Path) -> list[Record]:
    records = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            records.append(Record(row["kind"], datetime.fromisoformat(row["t"]), row["data"]))
    records.sort(key=lambda r: r.t)
    return records


def plan_replay(records: list[Record], server_start: datetime, speed: float) -> list[ReplayStep]:
    """기록의 상대 시간 간격을 1/speed로 줄여 보낼 계획을 만든다.

    재생 서버의 시계도 speed배로 돌기 때문에, 자세 샘플의 captured_at은 server_start + 기록상 경과 시간이 된다.
    """
    if not records:
        return []
    t0 = records[0].t
    steps = []
    for r in records:
        offset = (r.t - t0).total_seconds()
        if r.kind == "sensor":
            steps.append(ReplayStep(offset / speed, "/api/sensors", dict(r.data)))
        elif r.kind == "posture":
            payload = dict(r.data) | {"captured_at": (server_start + timedelta(seconds=offset)).isoformat()}
            steps.append(ReplayStep(offset / speed, "/api/posture", payload))
    return steps
