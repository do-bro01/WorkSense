"""기록 파일을 서버에 배속으로 다시 보낸다. 서버도 같은 배속 시계로 켜져 있어야 한다.

    # 보통은 run.py가 서버와 함께 켜 준다
    uv run python scripts/run.py --replay data/recordings/session.jsonl --speed 10

    # 직접 쓸 때: 서버를 WORKSENSE_CLOCK_SPEED=10으로 켠 뒤
    uv run python scripts/replay.py data/recordings/session.jsonl --speed 10
"""

import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.recording import load_records, plan_replay  # noqa: E402

DEFAULT_URL = os.environ.get("WORKSENSE_API_URL", "http://127.0.0.1:8000")


def main() -> None:
    parser = argparse.ArgumentParser(description="기록 배속 재생")
    parser.add_argument("file", type=Path, help="기록 파일 (export_recording.py로 만든 JSONL)")
    parser.add_argument("--speed", type=float, default=10.0, help="배속 (서버의 WORKSENSE_CLOCK_SPEED와 같아야 한다)")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    args = parser.parse_args()

    records = load_records(args.file)
    if not records:
        sys.exit("[replay] 기록이 비어 있습니다.")

    with httpx.Client(base_url=args.url, timeout=5.0) as client:
        health = client.get("/api/health").json()
        if abs(health.get("clock_speed", 1) - args.speed) > 1e-9:
            sys.exit(
                f"[replay] 서버 배속({health.get('clock_speed', 1)})과 재생 배속({args.speed})이 다릅니다. "
                "서버를 WORKSENSE_CLOCK_SPEED로 같은 배속에 켜 주세요."
            )
        steps = plan_replay(records, server_start=datetime.fromisoformat(health["time"]), speed=args.speed)
        span_min = (records[-1].t - records[0].t).total_seconds() / 60
        print(f"[replay] {len(steps)}건, 기록 {span_min:.0f}분을 약 {span_min / args.speed:.1f}분 동안 재생합니다 (×{args.speed:g})")

        started = time.monotonic()
        failed = 0
        for i, step in enumerate(steps, 1):
            wait = step.at_real_sec - (time.monotonic() - started)
            if wait > 0:
                time.sleep(wait)
            try:
                res = client.post(step.path, json=step.payload)
                if res.status_code >= 400:
                    failed += 1
                    print(f"[replay] {step.path} {res.status_code}: {res.text[:200]}")
            except httpx.HTTPError as exc:
                failed += 1
                print(f"[replay] 전송 실패: {exc}")
            if i % 200 == 0:
                print(f"[replay] {i}/{len(steps)}")
        print(f"[replay] 끝. 실패 {failed}건")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[replay] 종료")
