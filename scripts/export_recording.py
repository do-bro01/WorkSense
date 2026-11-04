"""DB의 센서·자세 기록을 기록 파일(JSONL)로 내보낸다. 발표용 배속 재생과 평가 데이터 정리에 쓴다.

    uv run python scripts/export_recording.py --last-minutes 120 --out data/recordings/session.jsonl
    uv run python scripts/export_recording.py --start 2026-10-28T14:00:00+09:00 --end 2026-10-28T16:00:00+09:00
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import db_path_from_env  # noqa: E402
from backend.app.database.db import Database  # noqa: E402
from backend.app.recording import export_records  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="기록 내보내기")
    parser.add_argument("--db", type=Path, default=None, help="DB 파일 (기본: WORKSENSE_DB_PATH 또는 data/worksense.db)")
    parser.add_argument("--start", type=datetime.fromisoformat, help="시작 시각 (ISO 8601, 시간대 포함)")
    parser.add_argument("--end", type=datetime.fromisoformat, help="끝 시각 (기본: 지금)")
    parser.add_argument("--last-minutes", type=float, help="지금부터 이만큼 이전까지")
    parser.add_argument("--out", type=Path, default=None, help="저장할 파일 (기본: data/recordings/<시각>.jsonl)")
    args = parser.parse_args()

    end = args.end or datetime.now(timezone.utc)
    if args.last_minutes:
        start = end - timedelta(minutes=args.last_minutes)
    elif args.start:
        start = args.start
    else:
        sys.exit("--start 또는 --last-minutes가 필요합니다.")
    for name, value in (("start", start), ("end", end)):
        if value.tzinfo is None:
            sys.exit(f"--{name}에 시간대를 넣어 주세요 (예: +09:00).")

    out = args.out or ROOT / "data" / "recordings" / f"{end.astimezone():%Y%m%d-%H%M}.jsonl"
    db = Database(args.db or db_path_from_env())
    n = export_records(db, start, end, out)
    print(f"[export] {n}줄을 {out}에 저장했습니다 ({start.isoformat()} ~ {end.isoformat()})")


if __name__ == "__main__":
    main()
