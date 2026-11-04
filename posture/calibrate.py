"""바른 자세 기준값 등록 (docs/specs/자세분석_프로세스.md 6장 M2).

    uv run python -m posture.calibrate --preview

서버가 켜져 있어야 한다 (`scripts/run.py`). 바른 자세로 30초 앉아 있으면 중앙값으로 기준값을 계산해
POST /api/calibration으로 등록한다. 실행 중인 자세 분석 프로세스는 다음 전송 때 새 기준값을 받아 간다.

윈도우는 카메라를 한 앱만 쓸 수 있어서, 자세 분석 프로세스가 카메라를 쓰는 중이면 열리지 않는다.
처음 등록할 때는 자세 분석 프로세스가 기준값을 기다리며 카메라를 열지 않으므로 그대로 하면 된다.
"""

import argparse
import sys
import time
from datetime import datetime, timezone

import httpx

from posture import preview
from posture.camera import Camera, CameraUnavailable
from posture.client import DEFAULT_URL, ServerApi
from posture.download_models import ensure_models
from posture.features import AbsoluteFeatures, baseline_from
from posture.landmarks import Detector
from posture.loop import analyze

TAG = "calibrate"
MIN_USABLE_SHARE = 0.5  # 얼굴을 찾은 프레임이 이 비율보다 적으면 등록하지 않는다


def main() -> None:
    parser = argparse.ArgumentParser(description="바른 자세 기준값 등록")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    parser.add_argument("--seconds", type=float, default=30.0, help="기록 시간(초)")
    parser.add_argument("--countdown", type=float, default=5.0, help="자세를 잡을 준비 시간(초)")
    parser.add_argument("--rate", type=float, default=2.0, help="초당 분석 횟수")
    parser.add_argument("--camera", type=int, default=0, help="카메라 번호")
    parser.add_argument("--backend", default=None, help="카메라 백엔드 강제 (윈도우: MSMF, DSHOW)")
    parser.add_argument("--preview", action="store_true", help="점을 그린 미리보기 창 띄우기 (저장 안 함)")
    args = parser.parse_args()

    with httpx.Client(base_url=args.url, timeout=5.0) as http:
        api = ServerApi(http)
        if not api.is_up():
            print(f"[{TAG}] 서버({args.url})에 연결할 수 없습니다. 먼저 `uv run python scripts/run.py`로 서버를 켜세요.")
            sys.exit(1)

        ensure_models()
        detector = Detector()
        try:
            with Camera(args.camera, args.backend) as cam:
                samples, total = record(cam, detector, args)
        except CameraUnavailable as exc:
            print(f"[{TAG}] {exc}")
            sys.exit(1)
        finally:
            detector.close()
            preview.close()

        if not samples or len(samples) < total * MIN_USABLE_SHARE:
            print(f"[{TAG}] 얼굴을 찾은 프레임이 {len(samples)}/{total}개뿐이라 등록하지 않았습니다. 화면 정면에 앉아 다시 해 주세요.")
            sys.exit(1)

        baseline = baseline_from(samples)
        new_id = api.save_calibration(baseline, datetime.now(timezone.utc), args.seconds, len(samples))
        shoulders = "어깨 포함" if baseline.neck is not None else "어깨가 잘 안 보여 얼굴 값만"
        print(f"[{TAG}] 기준값 {new_id}번 등록 완료 ({len(samples)}/{total}개 프레임, {shoulders})")


def record(cam: Camera, detector: Detector, args) -> tuple[list[AbsoluteFeatures], int]:
    print(f"[{TAG}] 카메라 {args.camera}번 ({cam.backend_name})")
    # 기준값은 거리에 민감하다. 미리보기를 보려고 다가가거나 키보드를 내려다본 채 등록하면 평소 자세가 나쁜 자세로 나온다 (M2 시험)
    print(
        f"[{TAG}] 평소 작업하는 거리에서 바르게 앉아 화면을 정면으로 보세요. 화면 쪽으로 다가가거나 키보드를 내려다보지 마세요.\n"
        f"[{TAG}] {args.countdown:.0f}초 뒤 {args.seconds:.0f}초 동안 기록합니다."
    )
    start = time.monotonic()
    rec_start = start + args.countdown
    samples: list[AbsoluteFeatures] = []
    total = 0
    for a in analyze(cam, detector, args.rate, TAG):
        now = time.monotonic()
        if now - rec_start >= args.seconds:
            break
        recording = now >= rec_start
        if recording:
            total += 1
            if a.features is not None:
                samples.append(a.features)
        if args.preview:
            left = (rec_start - now) if not recording else args.seconds - (now - rec_start)
            label = f"{'REC' if recording else 'READY'} {left:4.1f}s {preview.describe(a.features)}"
            if not preview.show(a.frame, a.landmarks, label):
                print(f"[{TAG}] 중단했습니다. 등록하지 않습니다.")
                sys.exit(1)
    return samples, total


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"[{TAG}] 중단")
        sys.exit(1)
