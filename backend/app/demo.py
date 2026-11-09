"""발표 시연용 시나리오 기록 (기획서 그림 2 상황).

실제 센서를 연결하기 전에도 핵심 흐름을 몇 분 안에 보여 주기 위한 가상 기록이다. 형식은
export_recording.py로 만든 기록과 같아서 같은 재생 기능(scripts/run.py --demo)으로 돌린다.
화면에는 "기록 재생 중"으로 표시되어 실제 데이터와 구분된다.

30분 동안의 이야기 (기록 시각 기준)
    0~2분    바른 자세로 작업 시작. CO2 750ppm, 온도 24°C, 습도 45%, 조도 420lux
    2~12분   창문을 닫은 채라 CO2가 분당 약 60ppm씩 오른다 (6분쯤 주의 단계)
    9분      고개가 화면 쪽으로 숙여진다 → 30초 뒤 WARNING
             → 자세 악화 + CO2 상승 중이 겹쳐 "일어나서 창문을 열고 5분 쉬세요" 권고 1개 (알림)
    12~17분  자리를 비우고 창문을 연다 → CO2가 떨어지고, 2분이 넘으면 휴식 → 권고를 '따름'으로 판정
    17~30분  돌아와 바른 자세. 23분쯤 해가 져서 책상이 어두워진다 → "조명을 켜 주세요" 권고
    27분     조명을 켠다 → '따름'
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

DURATION_MIN = 30
SENSOR_EVERY_SEC = 10
POSTURE_EVERY_SEC = 2

GOOD = {"face_scale_ratio": 1.0, "head_top_ratio": 1.0, "head_pitch_delta_deg": 2.0, "neck_ratio": 1.0}
BAD = {"face_scale_ratio": 1.05, "head_top_ratio": 1.30, "head_pitch_delta_deg": 14.0, "neck_ratio": 0.80}


def _co2(m: float) -> float:
    if m < 2:
        return 750
    if m < 12:
        return 750 + 62 * (m - 2)  # 12분에 약 1370ppm
    if m < 17:
        return 1370 - 150 * (m - 12)  # 창문을 열어 빠르게 떨어진다
    return 620 + 6 * (m - 17)


def _lux(m: float) -> float:
    if 23 <= m < 27:
        return 140  # 어두워짐
    return 420


def _away(m: float) -> bool:
    return 12 <= m < 17


def _bad_posture(m: float) -> bool:
    return 9 <= m < 12


def demo_records(start: datetime | None = None, seed: int = 7) -> list[dict]:
    """시연 기록 한 줄씩 (JSON으로 쓸 dict). 같은 seed면 항상 같은 기록이다."""
    rng = random.Random(seed)
    start = start or datetime(2026, 11, 11, 5, 0, tzinfo=timezone.utc)
    rows = []
    for sec in range(0, DURATION_MIN * 60 + 1, SENSOR_EVERY_SEC):
        m = sec / 60
        rows.append({
            "kind": "sensor",
            "t": (start + timedelta(seconds=sec)).isoformat(),
            "data": {
                "device_id": "esp32-demo",
                "co2_ppm": round(_co2(m) + rng.gauss(0, 8)),
                "temperature_c": round(24.0 + 0.04 * m + rng.gauss(0, 0.05), 1),
                "humidity_pct": round(45 + rng.gauss(0, 0.4), 1),
                "illuminance_lux": round(_lux(m) + rng.gauss(0, 6)),
                "uptime_ms": 600_000 + sec * 1000,
            },
        })
    for sec in range(0, DURATION_MIN * 60 + 1, POSTURE_EVERY_SEC):
        m = sec / 60
        data: dict = {"camera_mode": "continuous", "calibration_id": 1}
        if _away(m):
            data["status"] = "no_person"
        else:
            base = BAD if _bad_posture(m) else GOOD
            data["status"] = "ok"
            data["features"] = {
                "face_scale_ratio": round(base["face_scale_ratio"] + rng.gauss(0, 0.015), 3),
                "head_top_ratio": round(base["head_top_ratio"] + rng.gauss(0, 0.02), 3),
                "head_pitch_delta_deg": round(base["head_pitch_delta_deg"] + rng.gauss(0, 1.2), 1),
                "neck_ratio": round(base["neck_ratio"] + rng.gauss(0, 0.02), 3),
            }
        rows.append({"kind": "posture", "t": (start + timedelta(seconds=sec)).isoformat(), "data": data})
    rows.sort(key=lambda r: (r["t"], r["kind"] != "sensor"))
    return rows


def write_demo(path: Path) -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = demo_records()
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(rows)
