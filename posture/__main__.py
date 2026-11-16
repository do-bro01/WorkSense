"""자세 분석 프로세스 (docs/specs/자세분석_프로세스.md 5장, 6장 M2·M3, 설계 2026-11-13 4장).

    uv run python -m posture                          # 보통은 scripts/run.py가 띄운다
    uv run python -m posture --mode interval --interval 10
    uv run python -m posture --preview                # 점을 그린 미리보기 창과 함께
    uv run python -m posture --live-port 0            # 라이브 뷰 서버 없이

웹캠을 분석해 POST /api/posture로 보낸다. GOOD / WARNING / BAD 판정은 서버가 한다. 영상·이미지는 저장하지 않는다.

- 라이브 뷰 서버(127.0.0.1:8001)를 먼저 띄운다. 대시보드 "자세 보기"와 "데이터 수집"이 여기에 붙는다.
- 기준값(calibration)이 없으면 카메라를 열지 않고 기다린다. 라이브 뷰 시청자가 오거나 웹에서 기준 자세 등록을
  누르면 카메라를 연다. 터미널의 `python -m posture.calibrate`도 그대로 쓸 수 있다.
- FastAPI 서버가 꺼져 있어도 멈추지 않는다. 샘플 전송만 실패하고, 라이브 뷰와 데이터 수집은 된다.
- 계속 켜기(continuous): 카메라를 열어 두고 초당 1~2회 분석한다. 맥 기본.
- 가끔 켜기(interval): 간격마다 카메라를 열어 몇 장 분석하고 중앙값 하나를 보낸 뒤 닫는다. 윈도우 기본.
- 라이브 뷰 시청자·데이터 수집·기준값 등록 중에는 계속 켜기로 초당 최대 8회 분석한다. 서버로 보내는 간격은
  원래 모드대로 지킨다.
- GET /api/control이 일시정지(회의·사용자)나 화면 잠금이면 카메라를 닫고 paused를 보낸다. 풀리면 다시 분석한다.
- 휴식(break)이면 카메라를 닫아 두고 10초마다 잠깐 열어 사람이 있는지만 본다. 자리를 떠났다가 돌아와
  연속 2번 보이면 휴식을 끝낸다 (이슈 #24).
- 카메라를 못 열거나 도중에 잃으면 camera_unavailable을 보내고 1분마다 다시 연다.
"""

import argparse
import sys
import time
from datetime import datetime, timezone

import cv2
import httpx

from posture import preview
from posture.break_watch import BreakWatch
from posture.calibration_job import CalibrationJob, SendThrottle
from posture.camera import Camera, CameraUnavailable
from posture.classifier import PostureClassifier
from posture.client import DEFAULT_URL, ServerApi
from posture.download_models import ensure_models
from posture.features import AbsoluteFeatures, to_relative
from posture.landmarks import Detector
from posture.live import LiveHub, LiveServer, frame_payload
from posture.loop import Analysis, analyze, burst
from posture.modes import combine_burst, default_mode, pause_reason
from posture.sample import Analyzer, average_probs, class_fields, make_sample

TAG = "posture"
REPORT_SEC = 60.0  # 이 간격마다 보낸 개수를 한 줄 출력한다
CONTROL_SEC = 5.0  # 서버 기준값·일시정지·화면 잠금 확인 간격. 멈춘 동안 paused도 이 간격으로 보낸다 (서버 stale 90초보다 짧게)
RETRY_SEC = 60.0  # 카메라를 못 열면 이 간격으로 다시 연다
INTERVALS = (5, 10, 30)  # 가끔 켜기 간격(초) 선택지
LIVE_RATE = 8.0  # 라이브 뷰·수집·기준값 등록 중 초당 분석 횟수
LIVE_PORT = 8001
BREAK_CHECK_SEC = 10.0  # 휴식 중 사람이 돌아왔는지 확인하는 간격
IDLE_SEC = 0.2  # 할 일이 없을 때 쉬는 간격 (라이브 뷰 요청에 바로 반응할 만큼 짧게)
CAL_COUNTDOWN_SEC = 5.0  # 웹 기준값 등록: 자세를 잡을 준비 시간
CAL_SECONDS = 30.0  # 웹 기준값 등록: 기록 시간
JPEG_WIDTH = 640
JPEG_QUALITY = 70


def now() -> datetime:
    return datetime.now(timezone.utc)


def hello_payload(baseline: AbsoluteFeatures | None) -> dict:
    """라이브 뷰가 처음 연결될 때 보내는 그리기용 연결선과 기준값."""
    from mediapipe.tasks.python import vision

    def pairs(conns) -> list[list[int]]:
        return [[c.start, c.end] for c in conns]

    face = vision.FaceLandmarksConnections
    return {
        "connections": {
            "face_oval": pairs(face.FACE_LANDMARKS_FACE_OVAL),
            "left_eye": pairs(face.FACE_LANDMARKS_LEFT_EYE),
            "right_eye": pairs(face.FACE_LANDMARKS_RIGHT_EYE),
            "left_eyebrow": pairs(face.FACE_LANDMARKS_LEFT_EYEBROW),
            "right_eyebrow": pairs(face.FACE_LANDMARKS_RIGHT_EYEBROW),
            "lips": pairs(face.FACE_LANDMARKS_LIPS),
            "nose": pairs(face.FACE_LANDMARKS_NOSE),
            "shoulders": [[11, 12]],
        },
        "baseline": baseline.as_baseline() if baseline is not None else None,
    }


def encode_jpeg(frame) -> bytes | None:
    h, w = frame.shape[:2]
    if w > JPEG_WIDTH:
        frame = cv2.resize(frame, (JPEG_WIDTH, round(h * JPEG_WIDTH / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    return buf.tobytes() if ok else None


class Runner:
    """서버 확인 → (멈춤) paused 전송 / (라이브·계속 켜기) 연속 분석 / (가끔 켜기) 한 번 분석 / (기준값 없음) 대기를 반복한다."""

    def __init__(self, api: ServerApi, args, hub: LiveHub, cam=None, detector=None, classifier: PostureClassifier | None = None):
        """cam, detector는 테스트에서 가짜를 넣을 때만 준다. classifier가 없으면 서버가 규칙으로 판정한다."""
        self.api = api
        self.args = args
        self.hub = hub
        self.mode = args.mode
        self.default_mode, self.default_interval = args.mode, args.interval  # 설정이 "자동"이면 돌아갈 값
        self.analyzer: Analyzer | None = None
        self.cam = cam if cam is not None else Camera(args.camera, args.backend)
        self.detector = detector if detector is not None else Detector()
        self.cal_countdown, self.cal_seconds = CAL_COUNTDOWN_SEC, CAL_SECONDS
        self.classifier = classifier
        self.break_watch: BreakWatch | None = None
        self.paused_for: str | None = None  # 지금 멈춰 있는 이유. 바뀔 때만 출력한다
        self.reason: str | None = None  # 마지막으로 읽은 일시정지 이유
        self.checked = 0.0  # 마지막 서버 확인 시각 (monotonic)
        self.server_up: bool | None = None
        self.told_no_calibration = False
        self.job: CalibrationJob | None = None
        self.throttle = SendThrottle(self._send_period())
        self.sent = self.no_face = 0
        self.reported = time.monotonic()

    def _send_period(self) -> float:
        return 1.0 / self.args.rate if self.mode == "continuous" else float(self.args.interval)

    # --- 서버 ---

    def send(self, sample: dict) -> int | None:
        """보내기 실패는 다음에 다시 보내면 되므로 프로세스를 멈추지 않는다."""
        try:
            latest = self.api.send(sample)
        except httpx.HTTPError as exc:
            if self.server_up is not False:
                print(f"[{TAG}] 전송 실패 (서버가 꺼져 있으면 켜질 때까지 라이브 뷰만 동작합니다): {exc}")
            self.server_up = False
            return None
        if self.server_up is False:
            print(f"[{TAG}] 서버에 다시 연결했습니다.")
        self.server_up = True
        return latest

    def use_baseline(self, cal_id: int, baseline: AbsoluteFeatures) -> None:
        print(f"[{TAG}] 기준값 {cal_id}번을 사용합니다.")
        self.analyzer = Analyzer(cal_id, baseline, self.mode)
        self.hub.set_hello(hello_payload(baseline))
        self.hub.set_status(calibration_id=cal_id)

    def reload_baseline(self) -> None:
        """다시 받지 못하면 지금 기준값으로 계속하고, 다음 확인에서 또 시도한다."""
        try:
            found = self.api.latest_calibration()
        except httpx.HTTPError:
            return
        if found is None:
            if self.analyzer is None and not self.told_no_calibration:
                print(f"[{TAG}] 등록된 바른 자세 기준값이 없습니다. 대시보드 '자세 보기'에서 등록하거나 `uv run python -m posture.calibrate`를 실행하세요.")
                self.told_no_calibration = True
            return
        if self.analyzer is None or found[0] != self.analyzer.calibration_id:
            self.use_baseline(*found)

    def apply_camera_settings(self, control: dict | None) -> None:
        """설정 화면에서 카메라 모드·간격을 골랐으면 따른다. 고르지 않았으면 실행 인자(OS 기본값)를 그대로 쓴다."""
        if not control:
            return  # 서버를 못 읽었으면 지금 모드 그대로
        if control.get("camera_mode"):
            mode, interval = control["camera_mode"], control.get("camera_interval_sec") or self.args.interval
        else:
            mode, interval = self.default_mode, self.default_interval  # "자동": 실행 인자(OS 기본값)로 돌아간다
        if mode == self.mode and interval == self.args.interval:
            return
        print(f"[{TAG}] 설정에 따라 {'계속 켜기' if mode == 'continuous' else f'가끔 켜기({interval}초 간격)'}로 분석합니다.")
        self.mode, self.args.interval = mode, interval
        if self.analyzer is not None:
            self.analyzer = Analyzer(self.analyzer.calibration_id, self.analyzer.baseline, mode)
        self.throttle.period = self._send_period()

    def check_server(self, force: bool = False) -> None:
        """CONTROL_SEC마다 기준값과 일시정지 상태를 읽는다. 서버가 꺼져 있으면 일시정지가 아닌 것으로 본다."""
        if not force and time.monotonic() - self.checked < CONTROL_SEC:
            return
        self.checked = time.monotonic()
        control = self.api.control()
        self.reason = pause_reason(control)
        self.apply_camera_settings(control)
        if self.analyzer is None:
            self.reload_baseline()

    # --- 분석 결과 처리 ---

    def classify(self, a: Analysis) -> tuple[str, dict[str, float]] | None:
        """학습한 모델의 (모델 이름, 자세 4가지 확률). 모델·기준값·얼굴이 없으면 None."""
        if self.classifier is None or self.analyzer is None or a.features is None or a.landmarks is None:
            return None
        try:
            return self.classifier.classify(a.landmarks, a.features, self.analyzer.baseline)
        except Exception as exc:  # onnxruntime 오류로 프로세스가 죽지 않게, 한 번 알리고 규칙으로 돌아간다
            print(f"[{TAG}] 자세 모델 실행 오류로 규칙 판정으로 바꿉니다: {exc}")
            self.classifier = None
            self.hub.set_status(model=None)
            return None

    def handle(self, a: Analysis) -> None:
        """분석 한 번: 라이브 뷰로 보내고, 수집 중이면 쌓고, 기준값 등록을 진행하고, 간격이 되면 서버로 보낸다."""
        t = now()
        rel = to_relative(a.features, self.analyzer.baseline) if (self.analyzer and a.features) else None
        result = self.classify(a)
        model = {"name": result[0], "probs": {k: round(v, 4) for k, v in result[1].items()}} if result else None
        if result:
            self.hub.set_status(model=result[0])
        if self.analyzer is None:
            status = "waiting_calibration"
        else:
            status = "ok" if a.features is not None else "no_person"
        baseline = self.analyzer.baseline if self.analyzer else None
        jpeg = encode_jpeg(a.frame) if self.hub.video_viewers else None
        self.hub.publish(frame_payload(t, status, a.landmarks, rel, baseline, model=model), jpeg)
        self.hub.record_add(t, a.landmarks, a.features)
        self.step_calibration(a.features)
        # 데이터 수집 중에는 다른 사람의 자세라 주인의 자세 기록·권고·평가에 섞이지 않게 보내지 않는다
        if self.analyzer is not None and not self.hub.is_recording() and self.throttle.ready(time.monotonic()):
            self.send_features(a.features, a.frame, a.landmarks, class_fields(result[1], result[0]) if result else None)
        elif self.args.preview:
            self.show_preview(a)

    def send_features(self, features, frame=None, landmarks=None, model_fields: dict | None = None) -> None:
        latest = self.send(self.analyzer.sample(features, now(), model_fields if features is not None else None))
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

    def show_preview(self, a: Analysis) -> None:
        if not preview.show(a.frame, a.landmarks, preview.describe(a.features)):
            sys.exit(0)

    def start_calibration_if_requested(self) -> None:
        if self.job is None and self.hub.take_calibration_request():
            print(f"[{TAG}] 웹에서 기준 자세 등록을 시작합니다.")
            self.job = CalibrationJob(time.monotonic(), self.cal_countdown, self.cal_seconds)

    def step_calibration(self, features) -> None:
        if self.job is None:
            return
        progress = self.job.feed(time.monotonic(), features)
        if not self.job.finished:
            self.hub.publish_event("calibration", progress)
            return
        result, self.job = self.job.result(), None
        if result is None:
            self.hub.publish_event("calibration", {**progress, "message": "얼굴을 찾은 프레임이 너무 적습니다. 화면 정면에 앉아 다시 해 주세요."})
        else:
            try:
                new_id = self.api.save_calibration(result, now(), self.cal_seconds, progress["frames"])
            except httpx.HTTPError:
                self.hub.publish_event("calibration", {**progress, "phase": "failed", "message": "서버에 저장하지 못했습니다. 서버가 켜져 있는지 확인해 주세요."})
            else:
                print(f"[{TAG}] 웹에서 기준값 {new_id}번을 등록했습니다.")
                self.use_baseline(new_id, result)
                self.hub.publish_event("calibration", {**progress, "calibration_id": new_id})
        self.hub.finish_calibration()

    # --- 상태별 동작 ---

    def live(self) -> bool:
        return self.hub.wants_camera() or self.job is not None

    def open_camera(self) -> None:
        if self.cam.is_open:
            return
        self.cam.open()
        self.hub.set_status(camera="open")
        if self.mode == "continuous" or self.live() or self.args.verbose:
            print(f"[{TAG}] 카메라 {self.args.camera}번 ({self.cam.backend_name}) 열림")

    def close_camera(self) -> None:
        if self.cam.is_open:
            self.cam.close()
            self.hub.set_status(camera="closed")

    def cancel_calibration(self, message: str) -> None:
        """진행 중인 웹 기준값 등록을 끝내고 화면에 알린다 (안내가 '기록 중'에 멈춰 있지 않게)."""
        if self.job is not None:
            self.hub.publish_event("calibration", {"phase": "failed", "left": 0, "frames": 0, "total": 0, "message": message})
        self.job = None
        self.hub.finish_calibration()

    def pause(self, reason: str) -> None:
        self.close_camera()
        self.cancel_calibration("일시정지되어 기준 자세 등록을 멈췄습니다. 다시 시작한 뒤 등록해 주세요.")
        if reason != self.paused_for:
            print(f"[{TAG}] 일시정지({reason}): 카메라를 닫았습니다.")
            self.paused_for = reason
        self.hub.publish(frame_payload(now(), "paused", None, None, None, pause_reason=reason))
        self.send(make_sample(now(), self.mode, status="paused", pause_reason=reason))
        self.wait(CONTROL_SEC, wake_on_live=False)  # 멈춘 동안은 라이브 뷰가 있어도 카메라를 열지 않는다

    def resume_if_paused(self) -> None:
        if self.paused_for is not None:
            print(f"[{TAG}] 다시 분석합니다.")
            self.paused_for = None
        self.break_watch = None

    def on_break(self) -> None:
        """휴식 중: 카메라를 잠깐 열어 사람이 있는지만 보고 닫는다. 돌아온 것이 확인되면 휴식을 끝낸다."""
        self.cancel_calibration("휴식 중이라 기준 자세 등록을 멈췄습니다.")
        if self.paused_for != "break":
            print(f"[{TAG}] 휴식: {BREAK_CHECK_SEC:.0f}초마다 자리에 돌아왔는지만 확인합니다.")
            self.paused_for = "break"
            self.break_watch = BreakWatch()
        started = time.monotonic()
        try:
            self.open_camera()
            items = burst(self.cam, self.detector, TAG)
        except CameraUnavailable:
            items = None  # 다른 앱이 카메라를 쓰는 중: 자리에 있는지 알 수 없으니 이번 확인은 세지 않는다
        finally:
            self.close_camera()
        self.hub.publish(frame_payload(now(), "paused", None, None, None, pause_reason="break"))
        self.send(make_sample(now(), self.mode, status="paused", pause_reason="break"))
        person = combine_burst([a.features for a in items]) is not None if items is not None else None
        if person is not None and self.break_watch.see(person):
            try:
                self.api.set_control(False)
            except httpx.HTTPError as exc:
                print(f"[{TAG}] 휴식을 끝내지 못했습니다: {exc}")
            else:
                print(f"[{TAG}] 자리에 돌아온 것을 확인해 휴식을 끝냈습니다.")
                self.reason = None
                self.resume_if_paused()
                return
        self.wait(BREAK_CHECK_SEC - (time.monotonic() - started), wake_on_live=False)

    def idle(self) -> None:
        """기준값이 없고 라이브 뷰도 없으면 카메라를 닫고 기다린다."""
        self.close_camera()
        time.sleep(IDLE_SEC)

    def continuous(self) -> None:
        """카메라를 열어 두고 분석한다. 서버를 확인할 때가 되거나, 라이브 상태가 바뀌면 돌아간다."""
        self.open_camera()
        live = self.live()
        rate = LIVE_RATE if live else self.args.rate
        for a in analyze(self.cam, self.detector, rate, TAG):
            self.handle(a)
            self.start_calibration_if_requested()
            if time.monotonic() - self.checked >= CONTROL_SEC or self.live() != live:
                return

    def interval_once(self) -> None:
        """카메라를 열고 몇 장 분석해 중앙값 하나를 보내고 닫는다. 남은 간격은 카메라 없이 기다린다."""
        started = time.monotonic()
        try:
            self.open_camera()
            items: list[Analysis] = burst(self.cam, self.detector, TAG)
        finally:
            self.close_camera()  # 다른 앱(줌·팀즈)이 쓸 수 있게 바로 놓아준다
        last = items[-1] if items else None
        results = [r for r in (self.classify(a) for a in items) if r is not None]
        probs = average_probs([r[1] for r in results])
        self.send_features(
            combine_burst([a.features for a in items]),
            last.frame if last else None,
            last.landmarks if last else None,
            class_fields(probs, results[-1][0]) if probs else None,
        )
        self.wait(self.args.interval - (time.monotonic() - started))

    def wait(self, seconds: float, wake_on_live: bool = True) -> None:
        """쉬는 동안에도 라이브 뷰 요청(wake_on_live)이나 일시정지 변화가 오면 바로 돌아간다."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(IDLE_SEC)
            if wake_on_live and self.live():
                return
            if time.monotonic() - self.checked >= CONTROL_SEC:
                self.check_server()
                if self.reason != self.paused_for:
                    return

    def camera_failed(self, exc: CameraUnavailable) -> None:
        self.close_camera()
        self.cancel_calibration("카메라를 열 수 없어 기준 자세 등록을 멈췄습니다.")
        print(f"[{TAG}] {exc}")
        print(f"[{TAG}] {RETRY_SEC:.0f}초 뒤 다시 엽니다.")
        self.hub.publish(frame_payload(now(), "camera_unavailable", None, None, None))
        self.send(make_sample(now(), self.mode, status="camera_unavailable"))
        self.wait(RETRY_SEC, wake_on_live=False)  # 다른 앱이 카메라를 쓰는 중이면 라이브 뷰가 있어도 1분 뒤에 다시 연다

    def step(self) -> None:
        self.check_server()
        if self.reason == "break":
            self.on_break()
            return
        if self.reason:
            self.pause(self.reason)
            return
        self.resume_if_paused()
        self.start_calibration_if_requested()
        try:
            if self.live() or (self.analyzer is not None and self.mode == "continuous"):
                self.continuous()
            elif self.analyzer is not None:
                self.interval_once()
            else:
                self.idle()
        except CameraUnavailable as exc:
            self.camera_failed(exc)

    def run(self) -> None:
        mode_text = "계속 켜기" if self.mode == "continuous" else f"가끔 켜기({self.args.interval}초 간격)"
        print(f"[{TAG}] {mode_text}로 분석합니다.")
        self.hub.set_hello(hello_payload(None))
        self.check_server(force=True)
        try:
            while True:
                self.step()
        finally:
            self.close_camera()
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
    parser.add_argument("--live-port", type=int, default=LIVE_PORT, help="라이브 뷰 서버 포트 (0이면 띄우지 않음)")
    args = parser.parse_args()

    ensure_models()
    hub = LiveHub()
    server = None
    if args.live_port:
        server = LiveServer(hub, args.live_port)
        try:
            port = server.start()
        except OSError as exc:
            print(f"[{TAG}] 라이브 뷰 서버를 {args.live_port}번 포트에 띄우지 못했습니다 ({exc}). 라이브 뷰 없이 계속합니다.")
            server = None
        else:
            print(f"[{TAG}] 라이브 뷰 서버: http://127.0.0.1:{port}")
    try:
        with httpx.Client(base_url=args.url, timeout=3.0) as http:
            Runner(ServerApi(http), args, hub, classifier=PostureClassifier.load()).run()
    finally:
        if server is not None:
            server.stop()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C는 run.py를 거치지 않고 이 프로세스에도 직접 들어온다. traceback 없이 끝낸다.
        print(f"[{TAG}] 종료")
