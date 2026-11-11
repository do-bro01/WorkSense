"""자세 분석 프로세스 (docs/specs/자세분석_프로세스.md 5장, 6장 M2·M3).

    uv run python -m posture                          # 보통은 scripts/run.py가 띄운다
    uv run python -m posture --mode interval --interval 10
    uv run python -m posture --preview                # 점을 그린 미리보기 창과 함께

기준값(calibration)을 받아 웹캠을 분석하고 POST /api/posture로 보낸다.
GOOD / WARNING / BAD 판정은 서버가 한다. 영상·이미지는 저장하지 않는다.

- 기준값이 없으면 카메라를 열지 않고 기다린다. 그동안 `python -m posture.calibrate`로 등록하면 된다
  (윈도우는 카메라를 한 앱만 쓸 수 있어서, 여기서 미리 열어 두면 calibration이 카메라를 못 연다).
- 응답의 latest_calibration_id가 바뀌면 새 기준값을 받는다.
- 계속 켜기(continuous): 카메라를 열어 두고 초당 1~2회 분석한다. 맥 기본.
- 가끔 켜기(interval): 간격마다 카메라를 열어 몇 장 분석하고 중앙값 하나를 보낸 뒤 닫는다. 윈도우 기본.
- GET /api/control이 일시정지(회의·사용자)나 화면 잠금이면 카메라를 닫고 paused를 보낸다. 풀리면 다시 분석한다.
- 카메라를 못 열거나 도중에 잃으면 camera_unavailable을 보내고 1분마다 다시 연다.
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
from posture.loop import Analysis, analyze, burst
from posture.modes import combine_burst, default_mode, pause_reason
from posture.sample import Analyzer, make_sample

TAG = "posture"
WAIT_SEC = 5.0  # 서버·기준값을 기다릴 때 다시 확인하는 간격
REPORT_SEC = 60.0  # 이 간격마다 보낸 개수를 한 줄 출력한다
CONTROL_SEC = 5.0  # 일시정지·화면 잠금 확인 간격. 멈춘 동안 paused도 이 간격으로 보낸다 (서버 stale 90초보다 짧게)
RETRY_SEC = 60.0  # 카메라를 못 열면 이 간격으로 다시 연다
INTERVALS = (5, 10, 30)  # 가끔 켜기 간격(초) 선택지


def now() -> datetime:
    return datetime.now(timezone.utc)


def wait_for_analyzer(api: ServerApi, mode: str) -> Analyzer:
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
                return Analyzer(cal_id, baseline, mode)
            if "calibration" not in told:
                print(f"[{TAG}] 등록된 바른 자세 기준값이 없습니다. 다른 터미널에서 `uv run python -m posture.calibrate`를 실행하세요.")
                told.add("calibration")
        time.sleep(WAIT_SEC)


class Runner:
    """control 확인 → (멈춤) paused 전송 / (평소) 모드별 분석 / (카메라 실패) camera_unavailable 후 재시도를 반복한다."""

    def __init__(self, api: ServerApi, analyzer: Analyzer, args):
        self.api = api
        self.analyzer = analyzer
        self.args = args
        self.mode = analyzer.camera_mode
        self.cam = Camera(args.camera, args.backend)
        self.detector = Detector()
        self.paused_for: str | None = None  # 지금 멈춰 있는 이유. 바뀔 때만 출력한다
        self.sent = self.no_face = 0
        self.reported = time.monotonic()

    # --- 서버 ---

    def send(self, sample: dict) -> int | None:
        """보내기 실패는 다음에 다시 보내면 되므로 프로세스를 멈추지 않는다."""
        try:
            return self.api.send(sample)
        except httpx.HTTPError as exc:
            print(f"[{TAG}] 전송 실패: {exc}")
            return None

    def pause_reason(self) -> str | None:
        return pause_reason(self.api.control())

    def reload_baseline(self) -> None:
        """다시 받지 못하면 지금 기준값으로 계속하고, 다음 응답에서 또 시도한다."""
        try:
            found = self.api.latest_calibration()
        except httpx.HTTPError as exc:
            print(f"[{TAG}] 새 기준값을 받지 못했습니다: {exc}")
            return
        if found is not None:
            print(f"[{TAG}] 새 기준값 {found[0]}번을 사용합니다.")
            self.analyzer = Analyzer(found[0], found[1], self.mode)

    def send_analysis(self, features, frame=None, landmarks=None) -> None:
        latest = self.send(self.analyzer.sample(features, now()))
        self.sent += 1
        self.no_face += features is None
        if latest is not None and latest != self.analyzer.calibration_id:
            self.reload_baseline()
        if time.monotonic() - self.reported >= REPORT_SEC:
            print(f"[{TAG}] 최근 {REPORT_SEC:.0f}초: {self.sent}개 전송 (얼굴 못 찾음 {self.no_face}개)")
            self.sent = self.no_face = 0
            self.reported = time.monotonic()
        if self.args.preview and frame is not None and not preview.show(frame, landmarks, preview.describe(features)):
            sys.exit(0)  # 미리보기 창에서 끄면 프로세스도 끝낸다

    # --- 상태별 동작 ---

    def wait(self, seconds: float) -> None:
        """CONTROL_SEC씩 쉬면서, 그사이 일시정지가 켜지면 바로 돌아간다."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            time.sleep(min(CONTROL_SEC, left))
            if self.pause_reason():
                return

    def pause(self, reason: str) -> None:
        self.cam.close()
        if reason != self.paused_for:
            print(f"[{TAG}] 일시정지({reason}): 카메라를 닫았습니다.")
            self.paused_for = reason
        self.send(make_sample(now(), self.mode, status="paused", pause_reason=reason))
        time.sleep(CONTROL_SEC)

    def resume_if_paused(self) -> None:
        if self.paused_for is not None:
            print(f"[{TAG}] 다시 분석합니다.")
            self.paused_for = None

    def open_camera(self) -> None:
        self.cam.open()
        if self.mode == "continuous" or self.args.verbose:
            print(f"[{TAG}] 카메라 {self.args.camera}번 ({self.cam.backend_name}) 열림")

    def continuous(self) -> None:
        """카메라를 열어 두고 분석한다. 일시정지가 켜지면 돌아간다 (카메라는 pause가 닫는다)."""
        if not self.cam.is_open:
            self.open_camera()
        checked = time.monotonic()
        for a in analyze(self.cam, self.detector, self.args.rate, TAG):
            self.send_analysis(a.features, a.frame, a.landmarks)
            if time.monotonic() - checked >= CONTROL_SEC:
                if self.pause_reason():
                    return
                checked = time.monotonic()

    def interval_once(self) -> None:
        """카메라를 열고 몇 장 분석해 중앙값 하나를 보내고 닫는다. 남은 간격은 카메라 없이 기다린다."""
        started = time.monotonic()
        try:
            self.open_camera()
            items: list[Analysis] = burst(self.cam, self.detector, TAG)
        finally:
            self.cam.close()  # 다른 앱(줌·팀즈)이 쓸 수 있게 바로 놓아준다
        last = items[-1] if items else None
        self.send_analysis(
            combine_burst([a.features for a in items]),
            last.frame if last else None,
            last.landmarks if last else None,
        )
        self.wait(self.args.interval - (time.monotonic() - started))

    def camera_failed(self, exc: CameraUnavailable) -> None:
        self.cam.close()
        print(f"[{TAG}] {exc}")
        print(f"[{TAG}] {RETRY_SEC:.0f}초 뒤 다시 엽니다.")
        self.send(make_sample(now(), self.mode, status="camera_unavailable"))
        self.wait(RETRY_SEC)

    def run(self) -> None:
        mode_text = "계속 켜기" if self.mode == "continuous" else f"가끔 켜기({self.args.interval}초 간격)"
        print(f"[{TAG}] {mode_text}로 분석합니다.")
        try:
            while True:
                reason = self.pause_reason()
                if reason:
                    self.pause(reason)
                    continue
                self.resume_if_paused()
                try:
                    if self.mode == "continuous":
                        self.continuous()
                    else:
                        self.interval_once()
                except CameraUnavailable as exc:
                    self.camera_failed(exc)
        finally:
            self.cam.close()
            self.detector.close()
            preview.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="자세 분석 프로세스")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    parser.add_argument(
        "--mode",
        choices=["continuous", "interval"],
        default=default_mode(sys.platform),
        help="계속 켜기 / 가끔 켜기 (기본: 윈도우 interval, 그 외 continuous)",
    )
    parser.add_argument("--interval", type=int, choices=INTERVALS, default=10, help="가끔 켜기 간격(초)")
    parser.add_argument("--rate", type=float, default=2.0, help="계속 켜기의 초당 분석 횟수 (1~2)")
    parser.add_argument("--camera", type=int, default=0, help="카메라 번호")
    parser.add_argument("--backend", default=None, help="카메라 백엔드 강제 (윈도우: MSMF, DSHOW)")
    parser.add_argument("--preview", action="store_true", help="점을 그린 미리보기 창 띄우기 (저장 안 함)")
    parser.add_argument("--verbose", action="store_true", help="가끔 켜기에서 카메라를 열 때마다 출력")
    args = parser.parse_args()

    ensure_models()
    with httpx.Client(base_url=args.url, timeout=3.0) as http:
        api = ServerApi(http)
        Runner(api, wait_for_analyzer(api, args.mode), args).run()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C는 run.py를 거치지 않고 이 프로세스에도 직접 들어온다. traceback 없이 끝낸다.
        print(f"[{TAG}] 종료")
