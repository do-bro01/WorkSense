"""자세 분석 프로세스 (docs/specs/자세분석_프로세스.md 6장 M2).

    uv run python -m posture            # 보통은 scripts/run.py가 띄운다
    uv run python -m posture --preview  # 점을 그린 미리보기 창과 함께

기준값(calibration)을 받아 초당 1~2회 웹캠을 분석하고 POST /api/posture로 보낸다.
GOOD / WARNING / BAD 판정은 서버가 한다. 영상·이미지는 저장하지 않는다.

- 기준값이 없으면 카메라를 열지 않고 기다린다. 그동안 `python -m posture.calibrate`로 등록하면 된다
  (윈도우는 카메라를 한 앱만 쓸 수 있어서, 여기서 미리 열어 두면 calibration이 카메라를 못 연다).
- 응답의 latest_calibration_id가 바뀌면 새 기준값을 받는다.
- 카메라를 못 열거나 도중에 잃으면 camera_unavailable을 보내고 종료 코드 1로 끝난다. 다시 열기는 M3에서 한다.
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
from posture.landmarks import Detector
from posture.loop import analyze
from posture.sample import Analyzer, make_sample

TAG = "posture"
CAMERA_MODE = "continuous"  # 가끔 켜기는 M3
WAIT_SEC = 5.0  # 서버·기준값을 기다릴 때 다시 확인하는 간격
REPORT_SEC = 60.0  # 이 간격마다 보낸 개수를 한 줄 출력한다


def wait_for_analyzer(api: ServerApi) -> Analyzer:
    """서버가 켜지고 기준값이 등록될 때까지 기다린다."""
    told = set()
    while True:
        try:
            latest = api.latest_calibration()
        except httpx.HTTPError:
            if "server" not in told:
                print(f"[{TAG}] 서버를 기다리는 중입니다...")
                told.add("server")
        else:
            if latest is not None:
                cal_id, baseline = latest
                print(f"[{TAG}] 기준값 {cal_id}번을 사용합니다.")
                return Analyzer(cal_id, baseline, CAMERA_MODE)
            if "calibration" not in told:
                print(f"[{TAG}] 등록된 바른 자세 기준값이 없습니다. 다른 터미널에서 `uv run python -m posture.calibrate`를 실행하세요.")
                told.add("calibration")
        time.sleep(WAIT_SEC)


def send(api: ServerApi, sample: dict) -> int | None:
    """보내기 실패는 다음 분석에서 다시 보내면 되므로 프로세스를 멈추지 않는다."""
    try:
        return api.send(sample)
    except httpx.HTTPError as exc:
        print(f"[{TAG}] 전송 실패: {exc}")
        return None


def reload_baseline(api: ServerApi, analyzer: Analyzer) -> Analyzer:
    """다시 받지 못하면 지금 기준값으로 계속하고, 다음 응답에서 또 시도한다."""
    try:
        found = api.latest_calibration()
    except httpx.HTTPError as exc:
        print(f"[{TAG}] 새 기준값을 받지 못했습니다: {exc}")
        return analyzer
    if found is None:
        return analyzer
    print(f"[{TAG}] 새 기준값 {found[0]}번을 사용합니다.")
    return Analyzer(found[0], found[1], CAMERA_MODE)


def run(api: ServerApi, analyzer: Analyzer, args) -> None:
    detector = Detector()
    try:
        with Camera(args.camera, args.backend) as cam:
            print(f"[{TAG}] 카메라 {args.camera}번 ({cam.backend_name}), 초당 {args.rate:g}회 분석")
            sent = no_face = 0
            reported = time.monotonic()
            for a in analyze(cam, detector, args.rate, TAG):
                latest = send(api, analyzer.sample(a.features, datetime.now(timezone.utc)))
                sent += 1
                no_face += a.features is None
                if latest is not None and latest != analyzer.calibration_id:
                    analyzer = reload_baseline(api, analyzer)
                if time.monotonic() - reported >= REPORT_SEC:
                    print(f"[{TAG}] 최근 {REPORT_SEC:.0f}초: {sent}개 전송 (얼굴 못 찾음 {no_face}개)")
                    sent = no_face = 0
                    reported = time.monotonic()
                if args.preview and not preview.show(a.frame, a.landmarks, preview.describe(a.features)):
                    return
    except CameraUnavailable as exc:
        print(f"[{TAG}] {exc}")
        send(api, make_sample(datetime.now(timezone.utc), CAMERA_MODE, status="camera_unavailable"))
        sys.exit(1)
    finally:
        detector.close()
        preview.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="자세 분석 프로세스")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    parser.add_argument("--rate", type=float, default=2.0, help="초당 분석 횟수 (1~2)")
    parser.add_argument("--camera", type=int, default=0, help="카메라 번호")
    parser.add_argument("--backend", default=None, help="카메라 백엔드 강제 (윈도우: MSMF, DSHOW)")
    parser.add_argument("--preview", action="store_true", help="점을 그린 미리보기 창 띄우기 (저장 안 함)")
    args = parser.parse_args()

    ensure_models()
    with httpx.Client(base_url=args.url, timeout=3.0) as http:
        api = ServerApi(http)
        run(api, wait_for_analyzer(api), args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C는 run.py를 거치지 않고 이 프로세스에도 직접 들어온다. traceback 없이 끝낸다.
        print(f"[{TAG}] 종료")
