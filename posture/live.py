"""라이브 뷰 로컬 서버 (설계 4.2).

자세 분석 프로세스 안에서 127.0.0.1에만 묶인 작은 HTTP 서버를 띄운다. 대시보드(vite 프록시 /posture-live)가
SSE로 점 좌표·특징값·모델 확률·(영상 켬일 때) JPEG를 받아 그린다. 영상은 FastAPI 서버와 DB로 가지 않는다.

    GET  /stream?video=0|1   SSE. 처음에 hello, 이후 분석마다 frame, 보조 이벤트(calibration)
    GET  /status             카메라·기준값·모델·시청자·수집 상태
    POST /calibrate          웹에서 바른 자세 기준값 등록 요청 (분석 루프가 진행한다)
    POST /record/start       데이터 수집 구간 시작 {participant, framing, pose}
    POST /record/stop        구간 끝 {discard?} → {frames, file}. 같은 자세의 예전 파일은 새 파일로 바뀐다 (다시 찍기)
    GET  /record/progress?participant=P1   저장된 구간 {segments: {"<구도>/<자세>": 프레임 수}}

분석 루프는 LiveHub에 결과를 넣기만 하고, HTTP 처리는 별도 스레드가 한다.
"""

import base64
import json
import threading
import time
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from posture.dataset import DATASET_DIR, SegmentWriter, frame_record, participant_progress
from posture.features import AbsoluteFeatures, Landmarks

PING_SEC = 15.0  # 새 메시지가 없을 때 연결 유지용 주석을 보내는 간격
MAX_RECORD_SEC = 180.0  # 수집 구간이 이보다 길면 버린다 (가장 긴 구간 60초의 3배). 화면이 끝을 못 알린 경우
LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")
BACKLOG = 64  # 느린 시청자를 위해 남겨 두는 최근 메시지 수


def _r(v: float) -> float:
    return round(float(v), 4)


def frame_payload(
    t: datetime,
    status: str,
    lm: Landmarks | None,
    features: dict | None,
    baseline: AbsoluteFeatures | None,
    *,
    model: dict | None = None,
    pause_reason: str | None = None,
) -> dict:
    """SSE frame 이벤트 내용. 점 좌표는 정규화(0~1), features는 기준 대비 값(to_relative)이다.

    기준값이 아직 없을 때(waiting_calibration)도 점은 보내서, 등록 전에 자기 모습을 확인할 수 있게 한다.
    """
    return {
        "t": t.isoformat(),
        "status": status,
        "pause_reason": pause_reason,
        "image": {"w": lm.image_width, "h": lm.image_height} if lm is not None else None,
        "face": [[_r(c) for c in p] for p in lm.face_mesh] if lm is not None and lm.face_mesh else None,
        "pose": [[_r(c) for c in p] for p in lm.pose_points] if lm is not None and lm.pose_points else None,
        "features": features,
        "baseline": {k: _r(v) for k, v in baseline.as_baseline().items()} if baseline is not None else None,
        "model": model,
    }


class LiveHub:
    """분석 루프와 HTTP 스레드가 함께 쓰는 상태. 모든 접근은 잠금 안에서 한다."""

    def __init__(self, dataset_root: Path = DATASET_DIR, max_record_sec: float = MAX_RECORD_SEC):
        self.dataset_root = Path(dataset_root)
        self.max_record_sec = max_record_sec
        self._record_started = 0.0
        self._cond = threading.Condition()
        self._seq = 0
        self._messages: deque[tuple[int, str, dict, bytes | None]] = deque(maxlen=BACKLOG)
        self._viewers = 0
        self._video_viewers = 0
        self._hello: dict = {}
        self._status: dict = {"camera": "closed", "calibration_id": None, "model": None}
        self._writer: SegmentWriter | None = None
        self._recording: dict | None = None
        self._calibration_requested = False
        self._calibration_active = False
        self._closed = False

    # --- 분석 루프 쪽 ---

    def publish(self, payload: dict, jpeg: bytes | None = None) -> None:
        self._push("frame", payload, jpeg)

    def publish_event(self, name: str, data: dict) -> None:
        self._push(name, data, None)

    def _push(self, name: str, data: dict, jpeg: bytes | None) -> None:
        with self._cond:
            self._seq += 1
            self._messages.append((self._seq, name, data, jpeg))
            self._cond.notify_all()

    def set_hello(self, hello: dict) -> None:
        with self._cond:
            self._hello = hello

    def set_status(self, **fields) -> None:
        with self._cond:
            self._status.update(fields)

    @property
    def viewers(self) -> int:
        with self._cond:
            return self._viewers

    @property
    def video_viewers(self) -> int:
        with self._cond:
            return self._video_viewers

    def wants_camera(self) -> bool:
        """시청자·수집·기준값 등록 중 하나라도 있으면 카메라가 필요하다."""
        with self._cond:
            return bool(self._viewers or self._writer or self._calibration_requested or self._calibration_active)

    def is_recording(self) -> bool:
        with self._cond:
            return self._writer is not None

    def record_add(self, t: datetime, lm: Landmarks | None, features: AbsoluteFeatures | None) -> None:
        """수집 중일 때만 쌓는다. 얼굴을 못 찾은 프레임(점 원본·특징값 없음)은 버린다."""
        if lm is None or features is None or lm.face_mesh is None:
            return
        with self._cond:
            if self._writer is not None:
                if time.monotonic() - self._record_started > self.max_record_sec:
                    self._abandon_recording("구간이 너무 길어 버렸습니다")
                    return
                self._writer.add(frame_record(t, lm, features))
                self._recording["frames"] = self._writer.count

    def take_calibration_request(self) -> bool:
        """요청이 있으면 한 번만 True. 이후 finish_calibration()까지 진행 중으로 본다."""
        with self._cond:
            if not self._calibration_requested:
                return False
            self._calibration_requested = False
            self._calibration_active = True
            return True

    def finish_calibration(self) -> None:
        with self._cond:
            self._calibration_requested = False
            self._calibration_active = False

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    # --- HTTP 쪽 ---

    def request_calibration(self) -> bool:
        with self._cond:
            if self._calibration_requested or self._calibration_active:
                return False
            self._calibration_requested = True
            return True

    def record_start(self, participant: str, framing: str, pose: str, now: datetime) -> None:
        """잘못된 값은 ValueError, 이미 수집 중이면 RuntimeError."""
        with self._cond:
            if self._writer is not None:
                raise RuntimeError("이미 수집 중입니다")
            self._writer = SegmentWriter(self.dataset_root, participant, framing, pose, now)
            self._recording = {"participant": participant, "framing": framing, "pose": pose, "frames": 0}
            self._record_started = time.monotonic()

    def _abandon_recording(self, why: str) -> None:
        """잠금 안에서 부른다. 화면이 끝을 알리지 못한 구간(새로고침, 탭 닫기)을 버려 카메라를 놓아준다."""
        if self._writer is not None:
            self._writer.discard()
            print(f"[live] 수집 구간({self._recording}): {why}")
        self._writer, self._recording = None, None

    def record_stop(self, discard: bool = False) -> dict:
        """수집 중이 아니면 RuntimeError."""
        with self._cond:
            writer, self._writer, self._recording = self._writer, None, None
        if writer is None:
            raise RuntimeError("수집 중이 아닙니다")
        if discard:
            writer.discard()
            return {"frames": 0, "file": None}
        count = writer.count
        path = writer.finish()
        return {"frames": count if path else 0, "file": str(path) if path else None}

    def status(self) -> dict:
        with self._cond:
            return {
                **self._status,
                "viewers": self._viewers,
                "recording": dict(self._recording) if self._recording else None,
                "calibrating": self._calibration_requested or self._calibration_active,
            }

    def _subscribe(self, video: bool) -> tuple[int, dict]:
        with self._cond:
            self._viewers += 1
            self._video_viewers += video
            return self._seq, dict(self._hello)

    def _unsubscribe(self, video: bool) -> None:
        with self._cond:
            self._viewers -= 1
            self._video_viewers -= video
            # 수집 화면은 기록하는 동안 늘 라이브 뷰에 붙어 있다. 시청자가 모두 나갔으면 화면이 닫힌 것이다
            if self._viewers == 0:
                self._abandon_recording("수집 화면이 닫혀 버렸습니다")

    def _wait(self, after: int, timeout: float) -> list[tuple[int, str, dict, bytes | None]] | None:
        """after 다음 메시지들. 시간이 지나면 빈 목록, 닫혔으면 None."""
        with self._cond:
            self._cond.wait_for(lambda: self._closed or self._seq > after, timeout)
            if self._closed:
                return None
            return [m for m in self._messages if m[0] > after]


def _sse(name: str, data: dict) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()


def _handler(hub: LiveHub):
    class Handler(BaseHTTPRequestHandler):
        server_version = "WorkSenseLive/1"

        def log_message(self, *args) -> None:  # 요청마다 출력하지 않는다
            pass

        def _json(self, code: int, body: dict) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self) -> dict | None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                return None
            return body if isinstance(body, dict) else None

        def _allowed(self, post: bool) -> bool:
            """이 노트북의 대시보드만 받는다. 다른 사이트의 요청(CSRF)과 DNS 리바인딩을 막는다."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in LOCAL_HOSTS:
                self._json(403, {"detail": "로컬 대시보드에서만 쓸 수 있습니다"})
                return False
            origin = self.headers.get("Origin")
            if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost", "::1"):
                self._json(403, {"detail": "다른 사이트에서 온 요청입니다"})
                return False
            if post and "application/json" not in (self.headers.get("Content-Type") or ""):
                self._json(415, {"detail": "Content-Type은 application/json이어야 합니다"})
                return False
            return True

        def do_GET(self) -> None:
            if not self._allowed(post=False):
                return
            url = urlparse(self.path)
            if url.path == "/stream":
                video = parse_qs(url.query).get("video", ["0"])[0] == "1"
                self._stream(video)
            elif url.path == "/status":
                self._json(200, hub.status())
            elif url.path == "/record/progress":
                participant = parse_qs(url.query).get("participant", [""])[0]
                try:
                    self._json(200, {"segments": participant_progress(hub.dataset_root, participant)})
                except ValueError as exc:
                    self._json(400, {"detail": str(exc)})
            else:
                self._json(404, {"detail": "없는 경로"})

        def do_POST(self) -> None:
            if not self._allowed(post=True):
                return
            path = urlparse(self.path).path
            body = self._body()
            if body is None:
                self._json(400, {"detail": "JSON 본문이 아닙니다"})
                return
            if path == "/calibrate":
                if hub.request_calibration():
                    self._json(202, {"accepted": True})
                else:
                    self._json(409, {"detail": "기준 자세 등록이 이미 진행 중입니다"})
            elif path == "/record/start":
                try:
                    hub.record_start(
                        str(body.get("participant", "")),
                        str(body.get("framing", "")),
                        str(body.get("pose", "")),
                        datetime.now(timezone.utc),
                    )
                except ValueError as exc:
                    self._json(400, {"detail": str(exc)})
                except RuntimeError as exc:
                    self._json(409, {"detail": str(exc)})
                else:
                    self._json(200, {"recording": True})
            elif path == "/record/stop":
                try:
                    self._json(200, hub.record_stop(bool(body.get("discard", False))))
                except RuntimeError as exc:
                    self._json(409, {"detail": str(exc)})
            else:
                self._json(404, {"detail": "없는 경로"})

        def _stream(self, video: bool) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            last, hello = hub._subscribe(video)
            try:
                self.wfile.write(_sse("hello", hello))
                self.wfile.flush()
                while True:
                    messages = hub._wait(last, PING_SEC)
                    if messages is None:
                        return
                    if not messages:
                        self.wfile.write(b": ping\n\n")
                    for seq, name, data, jpeg in messages:
                        last = seq
                        if name == "frame" and video and jpeg is not None:
                            data = {**data, "jpeg": base64.b64encode(jpeg).decode()}
                        self.wfile.write(_sse(name, data))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return  # 브라우저가 탭을 닫았다
            finally:
                hub._unsubscribe(video)

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class LiveServer:
    def __init__(self, hub: LiveHub, port: int):
        self.hub = hub
        self.port = port
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> int:
        """서버를 띄우고 실제 포트를 돌려준다 (0이면 빈 포트). 포트가 이미 쓰이면 OSError."""
        self._server = _Server(("127.0.0.1", self.port), _handler(self.hub))
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.1,), name="live-server", daemon=True)
        self._thread.start()
        return self._server.server_address[1]

    def stop(self) -> None:
        self.hub.close()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
