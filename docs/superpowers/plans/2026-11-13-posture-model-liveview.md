# 자세 모델·라이브 뷰·휴식 버튼·권고 보완 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 자세 분석 프로세스에 라이브 뷰·데이터 수집·직접 학습한 자세 분류 신경망을 붙이고, 서버·대시보드에 아래 보기·종류별 권고·휴식 버튼·권고 반응·다시 알리기를 더한다.

**Architecture:** 자세 분석 프로세스(`posture/`)가 127.0.0.1:8001에 표준 라이브러리 HTTP 서버를 띄워 SSE로 점 좌표·확률·(선택) JPEG를 브라우저에 보내고, 데이터 수집 파일을 직접 쓴다. 학습은 `posture/train.py`(PyTorch, train 그룹)로 하고 ONNX를 `posture/model/`에 커밋해 실행은 onnxruntime으로 한다. 서버는 샘플의 새 필드로 나쁜 자세 종류와 아래 보기 시간을 추적하고, Context Engine 규칙과 대시보드가 이를 쓴다.

**Tech Stack:** Python 3.12, uv, MediaPipe Tasks, OpenCV, FastAPI, SQLite, PyTorch(학습만), onnxruntime, scikit-learn, React 19 + Vite 8 + TypeScript, Playwright(확인)

**Spec:** [docs/superpowers/specs/2026-11-13-posture-model-liveview-design.md](../specs/2026-11-13-posture-model-liveview-design.md)

## Global Constraints

- Python `>=3.12,<3.13`, Node `>=24 <25`. 실행은 `uv run`, 프론트는 `nvm use`(24) 뒤 `npm`.
- 맥과 윈도우 둘 다 동작. 경로는 `pathlib`. OS 전용 처리는 `posture/camera.py` 한 곳.
- 영상·이미지를 디스크에 저장하지 않는다. 저장하는 것은 점 좌표와 라벨뿐.
- 실행 의존성에 torch를 넣지 않는다. `onnxruntime`은 기본 의존성, `torch`·`onnx`는 `--group train`.
- 모델 파일이 없거나 `INPUT_VERSION`이 다르면 규칙 판정으로 그대로 동작해야 한다.
- 자세 클래스 이름(고정): `good`, `closer`, `neck_forward`, `slouch`, `looking_down`. 나쁜 자세 = `neck_forward`, `slouch`.
- 구도 이름(고정): `shoulders`, `head_only`. 수집 구간 이름: `baseline` + 위 5개.
- 라이브 서버 기본 포트 8001 (`--live-port`, 0이면 끔). vite 프록시 접두사 `/posture-live`.
- 라이브 시청자가 있을 때 분석 최대 8회/초. 서버 전송은 계속 켜기 2회/초, 가끔 켜기 간격마다 1개(지금과 같음).
- 코드 주석·문서·커밋 메시지는 한국어(저장소 관례). 커밋 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 테스트: `uv run pytest -q` 전체 통과, `npm run build`·`npm run lint` 통과.

## Review Focus

- 브라우저 탭을 갑자기 닫아 SSE 연결이 끊김 → 시청자 수가 줄고 원래 카메라 모드로 돌아가며 분석 루프는 멈추지 않는다 (Task 4 테스트).
- 수집 시작 후 얼굴을 한 번도 못 찾음(가림, 자리 비움) → 끝낼 때 파일을 만들지 않고 `frames: 0`을 돌려주며 화면이 다시 찍기를 권한다 (Task 3, 4, 7).
- 참가자 번호에 경로 문자(`../x`, `P1/..`) → 400, 파일 시스템 밖에 쓰지 않는다 (Task 4).
- 모델 메타의 입력 버전·입력 길이가 코드와 다름, ONNX 파일 일부만 있음 → 경고 한 줄 후 규칙 판정 (Task 9).
- 서버 재시작 → 아래 보기 시간과 나쁜 자세 종류가 DB 재생으로 복원된다 (Task 10, 11).

---

## Phase A — 라이브 뷰와 데이터 수집 (11/15까지)

### Task 1: 점 좌표 원본 보존

**Files:**
- Modify: `posture/features.py` (`Landmarks`), `posture/landmarks.py` (`Detector.detect`)
- Test: `posture/tests/test_landmarks_raw.py`

**Interfaces:**
- Produces: `Landmarks.face_mesh: tuple[tuple[float, float, float], ...] | None` (478점, 정규화 0~1), `Landmarks.pose_points: tuple[tuple[float, float, float, float], ...] | None` (33점, x·y·z·visibility). 둘 다 기본값 `None`이라 기존 생성 코드는 그대로 동작.

- [ ] **Step 1: 실패하는 테스트** — `test_landmarks_default_raw_none`: 기존 인자만으로 `Landmarks(...)`를 만들면 `face_mesh is None and pose_points is None`; `test_compute_features_ignores_raw`: 같은 점에 `face_mesh=((0.5,0.5,0.0),)*478`을 넣어도 `compute_features` 결과가 같다.
- [ ] **Step 2: 실패 확인** — `uv run pytest posture/tests/test_landmarks_raw.py -v` → `unexpected keyword argument 'face_mesh'`
- [ ] **Step 3: 구현** — 두 필드를 dataclass 끝에 기본값 `None`으로 추가. `detect`에서 `face.face_landmarks[0]`·`pose.pose_landmarks[0]`을 튜플로 담는다(visibility가 None이면 0.0).
- [ ] **Step 4: 통과 확인** — `uv run pytest -q` 전체 PASS
- [ ] **Step 5: 커밋** — `자세 분석: 얼굴·몸 점 좌표 원본을 Landmarks에 함께 담기`

### Task 2: 모델 입력 (순수 함수)

**Files:**
- Create: `posture/model_input.py`
- Test: `posture/tests/test_model_input.py`

**Interfaces:**
- Consumes: `Landmarks`(Task 1), `AbsoluteFeatures`, `to_relative`, `MIN_VISIBILITY`
- Produces:
  - `INPUT_VERSION = 1`, `CLASSES = ("good","closer","neck_forward","slouch","looking_down")`, `BAD_CLASSES = ("neck_forward","slouch")`
  - `FACE_POINTS: tuple[int, ...]` — MediaPipe FACE_OVAL 36점 + `1, 33, 263, 61, 291` (중복 제거, 정렬 유지)
  - `head_angles(rotation) -> tuple[float, float, float]` (pitch, yaw, roll, 도). pitch는 `features.pitch_from_rotation`과 같은 값
  - `face_input(lm, current: AbsoluteFeatures, base: AbsoluteFeatures) -> np.ndarray | None` (float32, 길이 `FACE_INPUT_LEN = len(FACE_POINTS)*3 + 6`)
  - `shoulder_input(lm, current, base) -> np.ndarray | None` (길이 `SHOULDER_INPUT_LEN = FACE_INPUT_LEN + 7`; 어깨 visibility < 0.5, 기준값에 어깨 값 없음, `face_mesh` 없음이면 None)
  - `choose_input(lm, current, base) -> tuple[str, np.ndarray] | None` — 어깨 입력이 되면 `("face_shoulder", x)`, 아니면 `("face", x)`, 얼굴 입력도 안 되면 None

- [ ] **Step 1: 실패하는 테스트**
  - `test_face_input_length_and_dtype`: 합성 `Landmarks`(478점 원 위에 배치, 얼굴 폭 0.2)로 `face_input` → `len == FACE_INPUT_LEN`, `dtype == float32`
  - `test_face_input_is_translation_and_scale_invariant`: 얼굴 점 전체를 (+0.1, +0.05) 옮기고 1.5배 키워도 점 부분(앞 `len(FACE_POINTS)*3`개)이 `atol=1e-5`로 같다
  - `test_relative_part_matches_to_relative`: 점 뒤 3개가 `[face_scale_ratio, head_top_ratio, head_pitch_delta_deg/30]`
  - `test_shoulder_input_none_when_low_visibility`: 어깨 visibility 0.3 → None, `choose_input(...)[0] == "face"`
  - `test_shoulder_input_none_when_baseline_has_no_shoulders`: `base.neck is None` → None
  - `test_choose_input_none_without_face_mesh`: `face_mesh=None` → None
- [ ] **Step 2: 실패 확인** — `uv run pytest posture/tests/test_model_input.py -v` → ImportError
- [ ] **Step 3: 구현** — 원점은 234·454 중점, 척도는 두 점의 **픽셀** 거리(정규화 좌표에 이미지 w·h를 곱해 계산, z는 x와 같은 척도로 w를 곱함). 어깨 7개 = `neck_ratio, shoulder_height_ratio, shoulder_tilt_delta_deg/10` + 두 어깨(화면 x로 왼쪽·오른쪽 정렬)의 (x, y)를 얼굴 원점·폭으로 정규화. 각도 3개는 `/30`.
- [ ] **Step 4: 통과 확인** — 위 명령 PASS
- [ ] **Step 5: 커밋** — `자세 모델: 점 좌표 입력 만들기 (얼굴 / 얼굴+어깨)`

### Task 3: 데이터 수집 파일

**Files:**
- Create: `posture/dataset.py`
- Test: `posture/tests/test_dataset.py`

**Interfaces:**
- Consumes: `Landmarks`, `AbsoluteFeatures`
- Produces:
  - `FRAMINGS = ("shoulders","head_only")`, `SEGMENT_POSES = ("baseline",) + CLASSES`
  - `DATASET_DIR = ROOT / "data" / "dataset"`
  - `valid_participant(pid: str) -> bool` — `^P[0-9]{1,3}$`만 True
  - `frame_record(t: datetime, lm: Landmarks, features: AbsoluteFeatures) -> dict` — 키 `t, image{w,h}, face, pose, rotation, abs_features`, 숫자는 소수 4자리
  - `class SegmentWriter(root: Path, participant: str, framing: str, pose: str, started: datetime)`: `.add(record: dict) -> None`, `.count: int`, `.finish() -> Path | None`(0개면 파일을 만들지 않고 None), `.discard() -> None`. 파일명 `<pose>-<YYYYmmddTHHMMSS>.jsonl.gz`, 경로 `root/participant/framing/`. 잘못된 participant·framing·pose는 `ValueError`
  - `@dataclass Segment(participant, framing, pose, path, frames: list[dict])`, `read_dataset(root: Path) -> list[Segment]`

- [ ] **Step 1: 실패하는 테스트** — `test_writer_roundtrip`(2개 add → finish 경로가 `P1/shoulders/good-…jsonl.gz`, `read_dataset`로 2프레임), `test_finish_without_frames_writes_nothing`(None, 폴더에 파일 없음), `test_discard_removes_partial`, `test_invalid_participant_rejected`(`"../x"`, `"P1/.."`, `"p1"`, `""` → ValueError), `test_invalid_pose_rejected`.
- [ ] **Step 2: 실패 확인** — `uv run pytest posture/tests/test_dataset.py -v`
- [ ] **Step 3: 구현** — 기록은 메모리 리스트에 모았다가 `finish()`에서 gzip으로 한 번에 쓴다 (90초×8회=720줄 정도라 충분). 임시 파일에 쓰고 `replace`로 옮긴다.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `자세 모델: 데이터 수집 파일 쓰기·읽기 (점 좌표만)`

### Task 4: 라이브 허브와 로컬 HTTP 서버

**Files:**
- Create: `posture/live.py`
- Test: `posture/tests/test_live.py`

**Interfaces:**
- Consumes: `SegmentWriter`, `valid_participant`, `frame_record`(Task 3)
- Produces:
  - `class LiveHub`:
    - `publish(payload: dict, jpeg: bytes | None = None) -> None` — 분석 루프가 매 분석마다 부른다. payload는 설계 4.2 `frame` 이벤트 모양(jpeg 제외)
    - `viewers: int`, `video_viewers: int` (속성)
    - `hello: dict` — 연결 직후 보낼 `hello` 이벤트 (연결선 목록, 기준값). `set_hello(d)`로 갱신
    - `record_start(participant, framing, pose, now) -> None` (이미 수집 중이면 `RuntimeError`), `record_add(t, lm, features) -> None`(수집 중일 때만 쌓음), `record_stop(discard: bool) -> dict` (`{"frames": n, "file": str|None}`)
    - `request_calibration() -> bool` (이미 진행 중이면 False), `take_calibration_request() -> bool`(루프가 한 번 꺼냄), `publish_event(name, data)` — `calibration` 같은 보조 이벤트
    - `wants_camera() -> bool` — 시청자·수집·기준값 요청 중 하나라도 있으면 True
  - `class LiveServer(hub: LiveHub, port: int)`: `.start() -> int`(실제 포트, 0이면 임의), `.stop()`. 경로: `GET /stream?video=0|1`, `GET /status`, `POST /calibrate`, `POST /record/start`, `POST /record/stop`. 127.0.0.1에만 묶는다
  - SSE 형식: `event: <name>\ndata: <json>\n\n`. `frame` 이벤트는 `video=1` 연결에만 `"jpeg": base64` 추가. 15초 동안 새 프레임이 없으면 `: ping` 주석 줄

- [ ] **Step 1: 실패하는 테스트**
  - `test_stream_sends_hello_then_frame`: 서버를 포트 0으로 띄우고 httpx 스트림 연결 → 첫 이벤트 `hello`, 다른 스레드에서 `publish({"status":"ok"})` → 다음 이벤트 `frame`의 status ok, `jpeg` 없음
  - `test_video_stream_gets_jpeg`: `?video=1` 연결에 `publish(..., jpeg=b"\xff\xd8x")` → `jpeg` 키가 base64
  - `test_viewer_count_drops_on_disconnect`: 연결 중 `hub.viewers == 1`, 클라이언트를 닫고 다음 publish 후 1초 안에 0
  - `test_record_start_stop_writes_file`(tmp 데이터 루트 주입), `test_record_stop_without_frames_returns_zero`(`{"frames":0,"file":None}`)
  - `test_record_start_rejects_bad_participant`(`"../x"` → 400), `test_record_start_twice_conflict`(409), `test_calibrate_twice_conflict`(두 번째 409)
- [ ] **Step 2: 실패 확인** — `uv run pytest posture/tests/test_live.py -v`
- [ ] **Step 3: 구현** — `ThreadingHTTPServer` + 데몬 스레드. 각 스트림 연결은 `threading.Condition`으로 새 프레임을 기다린다. 쓰기에서 `BrokenPipeError`/`ConnectionResetError`가 나면 시청자 수를 줄이고 끝낸다. `LiveHub(dataset_root: Path = DATASET_DIR)`로 테스트에서 경로를 바꾼다. 응답 JSON에 `Cache-Control: no-store`.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `자세 분석: 라이브 뷰 로컬 서버 (SSE, 데이터 수집, 기준값 요청)`

### Task 5: 분석 루프에 라이브 뷰·웹 기준값 등록 연결

**Files:**
- Create: `posture/calibration_job.py`
- Modify: `posture/__main__.py` (`Runner`, `main`, `wait_for_analyzer` 제거), `posture/loop.py`
- Test: `posture/tests/test_calibration_job.py`, `posture/tests/test_send_throttle.py`

**Interfaces:**
- Consumes: `LiveHub`, `LiveServer`(Task 4), `baseline_from`, `ServerApi.save_calibration`
- Produces:
  - `class CalibrationJob(started: float, countdown: float = 5.0, seconds: float = 30.0)`: `.feed(now: float, features: AbsoluteFeatures | None) -> dict` (`{"phase": "countdown"|"recording"|"done"|"failed", "left": float, "frames": int}`), `.result() -> AbsoluteFeatures | None` (얼굴 찾은 비율 < 0.5면 None — 기존 calibrate.py의 `MIN_USABLE_SHARE`와 같음)
  - `class SendThrottle(period: float)`: `.ready(now: float) -> bool` — 마지막 전송 뒤 period가 지났으면 True로 바꾸고 기록
  - `Runner`: `analyzer: Analyzer | None`. 기준값이 없으면 `hub.wants_camera()`일 때만 카메라를 연다. 시청자·수집·기준값 요청이 있으면 계속 켜기로 `LIVE_RATE = 8.0`회 분석, 서버 전송은 `SendThrottle(1/args.rate)`(계속 켜기) 또는 `args.interval`(가끔 켜기). 5초마다 서버 기준값·control 확인(서버가 꺼져 있어도 계속 돈다)
  - `main()`에 `--live-port`(기본 8001) 추가

- [ ] **Step 1: 실패하는 테스트** — `test_job_phases`(0~5초 countdown, 5~35초 recording, 35초 이후 done), `test_job_fails_when_face_rare`(recording 중 30%만 얼굴 → `result() is None`, phase failed), `test_job_baseline_is_median`, `test_throttle_period`(0.0 True, 0.3 False, 0.5 True, period 0.5).
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — `CalibrationJob`·`SendThrottle`은 순수. `Runner` 루프: 매 분석 결과로 `hub.publish(payload, jpeg)`(jpeg는 `hub.video_viewers > 0`일 때만 `cv2.imencode(".jpg", 가로 640으로 줄인 프레임, [IMWRITE_JPEG_QUALITY, 70])`), `hub.record_add(...)`, 기준값 요청이 있으면 `CalibrationJob` 진행 이벤트를 `publish_event("calibration", ...)`로 보내고 끝나면 `save_calibration` 후 새 `Analyzer`. `hello`에는 `vision.FaceLandmarksConnections`의 FACE_OVAL·LEFT_EYE·RIGHT_EYE·LIPS와 어깨 연결 `[[11,12]]`, 현재 기준값을 넣는다. 일시정지면 카메라를 닫고 `status: paused` payload만 publish.
- [ ] **Step 4: 통과 확인** — `uv run pytest -q` 전체
- [ ] **Step 5: 수동 확인** — `uv run python -m posture --live-port 8001` 실행 후 `curl -N 'http://127.0.0.1:8001/stream'`에 hello·frame 이벤트가 오는지, `curl -X POST .../calibrate` 후 `calibration` 이벤트가 오는지. (카메라는 김도형이 앞에 있을 때)
- [ ] **Step 6: 커밋** — `자세 분석: 라이브 뷰 연결, 웹에서 기준값 등록, 서버 없이도 동작`

### Task 6: 대시보드 화면 이동과 자세 보기

**Files:**
- Create: `frontend/src/useHashRoute.ts`, `frontend/src/useLiveStream.ts`, `frontend/src/live/LiveCanvas.tsx`, `frontend/src/live/ModelPanel.tsx`, `frontend/src/pages/PosturePage.tsx`, `frontend/src/live/types.ts`
- Modify: `frontend/src/App.tsx`, `frontend/src/components/Header.tsx`, `frontend/vite.config.ts`, `frontend/src/index.css`, `scripts/mock_posture.py`
- Test: `scripts/check_live.py` (Playwright)

**Interfaces:**
- Consumes: SSE `hello`/`frame`/`calibration` (Task 4·5), `POST /posture-live/calibrate`
- Produces:
  - `useHashRoute(): '/' | '/posture' | '/collect' | '/settings'`
  - `useLiveStream(video: boolean): { status: 'connecting'|'open'|'offline', hello: LiveHello | null, frame: LiveFrame | null, calibration: CalibrationEvent | null }` — EventSource를 `/posture-live/stream?video=0|1`로 연다. 끊기면 3초 뒤 다시 연결
  - `<LiveCanvas hello frame showVideo />` — 거울 좌우 반전, 연결선·점·이마 끝 점·어깨선, 기준 이마선·기준 얼굴 윤곽(점선)·기준 어깨선, 변화량 글자("이마 +27%", "고개 +12°")
  - `<ModelPanel frame posture />` — 5개 확률 막대(라벨 한국어: 바른 자세 / 다가가기 / 목 빼기 / 상체 숙이기 / 아래 보기), 모델 이름(얼굴 / 얼굴+어깨 / 모델 없음·규칙), 서버 자세 상태와 지속 시간
  - `scripts/mock_posture.py --live`: 8001에 같은 SSE를 흉내 낸다 (합성 얼굴 점이 천천히 고개를 숙였다 드는 움직임, 확률도 따라 변함). 서버 샘플도 지금처럼 보낸다
- vite 프록시: `'/posture-live': { target: 'http://127.0.0.1:8001', rewrite: p => p.replace(/^\/posture-live/, '') }`

- [ ] **Step 1: 확인 스크립트 먼저** — `scripts/check_live.py`: `with_server.py`로 백엔드+vite+`mock_posture.py --live`를 띄우고 `#/posture`에서 (a) 캔버스가 보이고 (b) "목 빼기" 등 막대 5개, (c) "영상 보기" 스위치가 꺼짐으로 시작, (d) 헤더 링크로 `#/`에 돌아오면 기존 권고 칸이 보이는지 확인. 스크린샷 `data/screens/live.png`.
- [ ] **Step 2: 실패 확인** — `uv run python scripts/check_live.py` → 요소 없음
- [ ] **Step 3: 구현** — 상태 화면: offline이면 "자세 분석이 꺼져 있어요 (`scripts/run.py`로 켜세요)", `waiting_calibration`이면 "기준 자세 등록" 버튼, paused면 이유 표시, `no_person`이면 "얼굴을 찾지 못했어요". "기준 자세 다시 잡기" 버튼은 `calibration` 이벤트로 카운트다운·진행 막대를 캔버스 위에 띄운다. 영상 스위치 상태는 `localStorage['ws.liveVideo']`(try/catch). 색은 기존 CSS 토큰만 쓴다.
- [ ] **Step 4: 통과 확인** — `uv run python scripts/check_live.py`, `npm run build`, `npm run lint`
- [ ] **Step 5: 커밋** — `대시보드: 자세 보기 화면 (라이브 점·기준 자세·모델 판정)`

### Task 7: 데이터 수집 화면

**Files:**
- Create: `frontend/src/pages/CollectPage.tsx`, `frontend/src/collect/steps.ts`, `frontend/src/collect/beep.ts`
- Modify: `frontend/src/App.tsx`, `frontend/src/index.css`
- Test: `frontend/src/collect/steps.test.ts`? — 프론트 테스트 러너가 없으므로 순수 함수는 `scripts/check_collect.py`(Playwright)로 화면 흐름을 확인한다

**Interfaces:**
- Consumes: `useLiveStream`, `<LiveCanvas>`(Task 6), `POST /posture-live/record/start|stop`
- Produces:
  - `steps.ts`: `POSES_IN_ORDER = ['baseline','good','closer','neck_forward','slouch','looking_down']`, `FRAMINGS_IN_ORDER = ['shoulders','head_only']`, `SEGMENT_SEC = {baseline: 30, default: 90}`, `COUNTDOWN_SEC = 3`, `POSE_GUIDE: Record<pose, {title, body}>`(한국어 안내 문구), `nextStep(progress) -> Step | null`
  - 진행 저장 `localStorage['ws.collect.<participant>']` = 끝낸 구간 목록과 프레임 수
- [ ] **Step 1: 확인 스크립트** — `scripts/check_collect.py`: mock 라이브로 P9 시작 → 동의 체크 → 기준 자세 "시작" → 카운트다운 숫자 3 → 기록 중 프레임 수 증가 → (테스트용 `?fast=1`이면 구간 2초) → 다음 단계로 넘어감 → "다시 찍기" 동작 → 마지막 표에 구간 12개
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 흐름은 설계 7장. 구도 A에서 `frame.model.name !== 'face_shoulder'`이고 어깨 visibility가 낮으면 "어깨가 잘 안 보여요" 경고, 구도 B 시작 전 안내. `record/stop`이 `frames: 0`이면 "얼굴을 찾지 못해 저장하지 않았어요. 다시 찍어 주세요." 시작·끝 삐 소리는 Web Audio OscillatorNode 0.15초. `?fast=1` 쿼리일 때만 구간 2초(확인용).
- [ ] **Step 4: 통과 확인** — check 스크립트, build, lint
- [ ] **Step 5: 커밋** — `대시보드: 데이터 수집 화면 (참가자 혼자 진행)`

---

## Phase B — 모델 (11/16~17)

### Task 8: 학습·평가 스크립트

**Files:**
- Create: `posture/train.py`, `posture/tests/synth.py`, `posture/tests/test_train.py`
- Modify: `pyproject.toml`, `uv.lock` (`uv add --group train torch onnx`)

**Interfaces:**
- Consumes: `read_dataset`(Task 3), `face_input`/`shoulder_input`/`CLASSES`/`INPUT_VERSION`(Task 2), `baseline_from`, `to_relative`
- Produces:
  - `posture/tests/synth.py`: `make_dataset(root: Path, participants: int, frames_per_segment: int, seed: int) -> None` — 자세마다 이마 높이·고개 각도·얼굴 크기를 다르게 한 합성 점 좌표를 `SegmentWriter`로 쓴다
  - `train.py`:
    - `@dataclass Frames(x_face, x_shoulder, has_shoulder, y, participant, framing, rel)` — `build_frames(segments) -> Frames` (참가자·구도별 `baseline` 구간으로 기준값을 구하고, baseline 구간 자체는 학습에서 뺀다)
    - `rule_is_bad(rel: dict) -> bool` — `head_top_ratio > 1.15 or head_pitch_delta_deg > 20` (서버 `posture.yaml`에서 값을 읽는다)
    - `class MLP(nn.Module)` 입력 → 64 → 32 → 5, ReLU, Dropout(0.2); 표준화 평균·표준편차를 버퍼로 들고 `forward` 첫 단계에서 적용
    - `train_mlp(x, y, val=None, seed=0, epochs=60) -> MLP` — 클래스 가중 CE, AdamW(lr 1e-3, wd 1e-4), 배치 256, val이 있으면 patience 8 조기 종료
    - `evaluate_loso(frames) -> dict` — 참가자 한 명씩 빼고 규칙·LR(기준 대비 특징값만)·MLP를 학습/평가. 학습 참가자 ≥ 3이면 1명을 검증용으로. 지표: 5분류 accuracy·macro-F1(LR, MLP), 나쁜 자세 F1·아래 보기 오경보율(세 방식), 구도별
    - `write_report(results, path)` → `docs/specs/자세모델_평가.md`
    - `export_onnx(model, path, input_len)` + `check_parity(model, path)` (onnxruntime과 최대 오차 ≤ 1e-4, 아니면 예외)
    - CLI: `python -m posture.train [--data data/dataset] [--out posture/model] [--report docs/specs/자세모델_평가.md] [--eval-only]`
  - `posture/model/meta.json`: `{"input_version":1,"classes":[...],"inputs":{"face":FACE_INPUT_LEN,"face_shoulder":SHOULDER_INPUT_LEN},"trained_at":"…","participants":n,"frames":n,"summary":{…}}`
- [ ] **Step 1: 실패하는 테스트** (torch 없으면 `pytest.importorskip("torch")`)
  - `test_build_frames_excludes_baseline_and_labels`
  - `test_rule_is_bad_thresholds` (1.16 → True, 1.14·pitch 19 → False, pitch 21 → True)
  - `test_loso_runs_on_synth`: `make_dataset(tmp, 4, 60, 0)` → `evaluate_loso` 결과에 참가자 4개 fold, MLP 5분류 accuracy > 0.8 (합성 데이터는 분리가 쉬움)
  - `test_two_participants_uses_fixed_epochs` (예외 없이 끝남)
  - `test_export_and_parity`: 학습한 MLP를 tmp에 ONNX로 내보내고 `check_parity` 통과, `meta.json` 키 확인
- [ ] **Step 2: 실패 확인** — `uv sync --group train && uv run pytest posture/tests/test_train.py -v`
- [ ] **Step 3: 구현** — 시드 고정(`torch.manual_seed`, numpy). 참가자 < 2면 교차 검증 생략하고 보고서에 "참가자 부족". 보고서는 표 4개(종합, 구도별, 아래 보기 오경보, MLP 혼동 행렬)와 참가자 수·프레임 수·날짜.
- [ ] **Step 4: 통과 확인** — 위 명령
- [ ] **Step 5: 커밋** — `자세 모델: 학습·평가 스크립트 (규칙 / 로지스틱 회귀 / 신경망, 참가자 단위 교차 검증)`

### Task 9: 실행 시 분류와 샘플 필드

**Files:**
- Create: `posture/classifier.py`
- Modify: `posture/sample.py` (`make_sample`, `Analyzer.sample`), `posture/modes.py` (`combine_burst` 확률 평균), `posture/__main__.py`, `pyproject.toml`·`uv.lock` (`uv add onnxruntime`)
- Test: `posture/tests/test_classifier.py`, `posture/tests/test_sample.py`(있으면 수정)

**Interfaces:**
- Consumes: `choose_input`, `CLASSES`, `BAD_CLASSES`, `INPUT_VERSION`(Task 2), `meta.json`(Task 8)
- Produces:
  - `class PostureClassifier`: `load(model_dir: Path = MODEL_DIR) -> PostureClassifier | None` (클래스 메서드; 파일 없음·버전 다름·입력 길이 다름이면 경고 출력 후 None), `.predict(name: str, x: np.ndarray) -> dict[str, float]`
  - `class_fields(probs: dict[str,float], model: str) -> dict` — `{"posture_class", "class_probs"(소수 4자리, 합 1로 재정규화), "model", "label", "bad_prob"}`
  - `average_probs(items: list[dict[str,float]]) -> dict[str,float] | None`
  - `make_sample(..., model_fields: dict | None = None)`, `Analyzer.sample(features, captured_at, model_fields=None)`
- [ ] **Step 1: 실패하는 테스트** — `test_load_missing_dir_returns_none`, `test_load_version_mismatch_returns_none`(meta의 input_version 2), `test_load_partial_files_returns_none`(face.onnx만 있음), `test_class_fields_bad`(neck_forward 0.7 → label bad, bad_prob = neck+slouch), `test_class_fields_looking_down_is_good_label`, `test_average_probs`, `test_make_sample_rejects_model_fields_without_ok`
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — `MODEL_DIR = Path(__file__).parent / "model"`. 세션 옵션은 CPU 기본. Runner는 분석마다 `choose_input` → `predict` → payload `model`과 서버 샘플 `model_fields`에 넣는다. 가끔 켜기는 묶음 확률 평균.
- [ ] **Step 4: 통과 확인** — `uv run pytest -q`
- [ ] **Step 5: 커밋** — `자세 분석: 학습한 모델로 자세 5가지 분류 (모델 없으면 규칙)`

---

## Phase C — 서버와 대시보드 (11/17~19)

### Task 10: 데이터 형식 v1.1 (샘플 새 필드, DB 열, 녹화)

**Files:**
- Modify: `backend/app/schemas.py` (`PostureClass`, `PostureModel`, `PostureSampleIn`), `backend/app/database/db.py` (`posture_readings` 열·이전·`insert_posture`·`_posture_row`), `backend/app/recording.py`, `scripts/replay.py`(필요 시)
- Test: `backend/tests/test_contract.py`, `backend/tests/test_db_migration.py`, `backend/tests/test_replay.py`

**Interfaces:**
- Produces: `PostureClass(str, Enum)` 5개, `PostureModel(str, Enum)` `face`/`face_shoulder`, `PostureSampleIn.posture_class: PostureClass | None`, `.class_probs: dict[PostureClass, float] | None`, `.model: PostureModel | None`
- [ ] **Step 1: 실패하는 테스트** — `test_sample_with_model_fields_ok`, `test_model_fields_rejected_when_not_ok`(422), `test_class_probs_must_sum_to_one`(0.9 → 422, 0.995 → OK), `test_class_probs_unknown_key_rejected`, `test_posture_model_fields_roundtrip_db`, `test_migration_adds_posture_model_columns`(옛 표에서 열을 추가하고 기존 행은 None)
- [ ] **Step 2: 실패 확인** — `uv run pytest backend/tests -q`
- [ ] **Step 3: 구현** — 열 `posture_class TEXT, class_probs TEXT(JSON), model TEXT`. 이전은 `_migrate_face_features`와 같은 `columns()` 확인 방식으로 `_migrate_posture_model`.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `서버: 자세 샘플에 모델 분류 결과 받기 (데이터형식 v1.1)`

### Task 11: 나쁜 자세 종류와 아래 보기 추적

**Files:**
- Modify: `backend/app/analysis/posture.py` (`PostureTracker`, `PostureRule`), `backend/app/config.py` (`load_posture_rule`), `backend/config/posture.yaml`, `backend/app/services/posture.py`, `backend/app/schemas.py` (`PostureView`), `backend/app/api/routes.py` (`current_context`)
- Test: `backend/tests/test_posture_state.py`, `backend/tests/test_api.py`

**Interfaces:**
- Produces:
  - `LookingDownRule(caution_after_min: float, recover_sec: float)`, `PostureRule.looking_down: LookingDownRule`
  - `PostureTracker.bad_kind: str | None` (나쁜 자세 이어지는 동안 가장 많이 나온 `neck_forward`/`slouch`, 나쁜 자세가 끝나면 None), `.kind: str | None`(마지막 ok 샘플의 class), `.looking_down_since: datetime | None`
  - `PostureMonitor.looking_down_minutes(now) -> float`, `.bad_kind(now)`, `.kind(now)` (stale이면 None/0)
  - `PostureView.kind, bad_kind, looking_down_minutes: float = 0, class_probs, model`
- [ ] **Step 1: 실패하는 테스트**
  - `test_bad_kind_majority`: neck 3개·slouch 1개 연속 나쁜 샘플 → `bad_kind == "neck_forward"`
  - `test_bad_kind_none_without_model`: 규칙 판정만 → None
  - `test_looking_down_not_bad`: looking_down 샘플 5분 → 자세 상태 good, `looking_down_minutes ≈ 5`
  - `test_looking_down_resets_after_recover`: looking_down 10분 → good 31초 → 0; good 20초 → 이어짐
  - `test_looking_down_resets_on_absence_and_gap`: no_person 10초 이상, 샘플 간격 > 90초 → 0
  - `test_looking_down_survives_restart`: DB에 샘플을 넣고 `create_app` 재생 후 `/api/context/current`의 `posture.looking_down_minutes` 유지
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 아래 보기는 `is_bad_sample`의 결과(나쁨 아님)와 별도로, `sample.posture_class == looking_down`일 때만 센다. yaml 기본값 `caution_after_min: 20`, `recover_sec: 30`.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `서버: 나쁜 자세 종류와 아래 보기 시간 추적`

### Task 12: Context Engine 종류별 권고와 아래 보기 권고

**Files:**
- Modify: `backend/app/schemas.py` (`IssueType.looking_down`), `backend/app/analysis/context.py` (`Situation`, `build_issues`, `reasons_for`), `backend/app/analysis/intervention.py` (`_followed`), `backend/app/services/context.py` (`situation`), `backend/config/context.yaml`, `frontend/src/format.ts`, `frontend/src/types.ts`, `frontend/src/components/RecommendationBox.tsx`(신호 목록), `frontend/src/components/Cards.tsx`(자세 카드)
- Test: `backend/tests/test_context_rules.py`, `backend/tests/test_intervention_rules.py`

**Interfaces:**
- Produces: `Situation.posture_kind: str | None = None`, `Situation.looking_down_minutes: float = 0`, `Situation.looking_down_caution_min: float = 20`; 자세 `Issue.state = posture_kind`; `Issue(type=looking_down, severity=caution, state="looking_down", since_min=looking_down_minutes)`; 규칙 id `fix_posture_neck`, `fix_posture_slouch`, `look_up` (문구는 설계 6.3 그대로)
- [ ] **Step 1: 실패하는 테스트** — `test_neck_kind_gets_neck_message`, `test_slouch_kind_gets_slouch_message`, `test_unknown_kind_falls_back_to_fix_posture`, `test_combined_rule_still_wins_with_kind`(자세 warning+neck, CO2 warning → `break_and_ventilate`), `test_looking_down_issue_after_20min`(19분 없음, 20분 있음), `test_look_up_rule`, `test_reason_text_by_kind`("목 빼기 3분 지속", "아래 보기 24분 지속"), `test_look_up_followed_when_reset`
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 대시보드: `ISSUE_LABELS.looking_down = '아래 보기'`, 자세 카드에 `POSTURE_KIND_LABELS`(목 빼기/상체 숙이기/아래 보기/다가가기/바른 자세)와 아래 보기 시간. 엔진 네트워크 신호는 자세 노드에 아래 보기 이슈도 활성으로 묶는다(노드 6개 유지).
- [ ] **Step 4: 통과 확인** — `uv run pytest -q`, `npm run build`
- [ ] **Step 5: 커밋** — `권고: 목 빼기·상체 숙이기 문구 나누기, 오래 아래 보기 권고`

### Task 13: 휴식 버튼 (이슈 #24)

**Files:**
- Create: `posture/break_watch.py`
- Modify: `backend/app/schemas.py` (`ControlReason.break_`, `PauseReason.break_` — 값 `"break"`), `backend/app/analysis/session.py` (`_is_present`), `posture/modes.py` (`pause_reason`), `posture/__main__.py` (휴식 중 동작), `posture/client.py` (`set_control`), `frontend/src/components/ControlButtons.tsx`, `frontend/src/format.ts`, `frontend/src/components/RecommendationBox.tsx`(휴식 중 문구)
- Test: `backend/tests/test_session_rules.py`, `backend/tests/test_control.py`, `posture/tests/test_break_watch.py`, `posture/tests/test_modes.py`

**Interfaces:**
- Produces:
  - `class BreakWatch`: `.see(person: bool) -> bool` — 휴식 중 확인 결과를 넣는다. 한 번 `False`를 본 뒤 `True`가 연속 2번이면 True(휴식 끝)
  - `ServerApi.set_control(paused: bool, reason: str | None) -> None`
  - `modes.pause_reason(control)`은 `break`도 그대로 돌려준다. Runner는 `break`면 카메라를 닫는 대신 `BREAK_CHECK_SEC = 10`마다 `burst`로 사람 확인 → `paused/break` 전송 → `BreakWatch`가 True면 `set_control(False, None)`
- [ ] **Step 1: 실패하는 테스트** — `test_break_sample_is_absent`(paused/break 샘플만 3분 → 휴식 1회, on_break), `test_meeting_is_still_present`, `test_control_accepts_break`, `test_break_watch_needs_absence_first`(True,True → False; True,False,True,True → True), `test_pause_reason_break`
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 버튼은 "회의 모드"와 "휴식" 두 개, 휴식 중에는 "휴식 중 · 돌아오면 자동으로 다시 시작해요" + "다시 시작". 기존 "일시정지" 버튼 제거(`user` 값은 API에 남김).
- [ ] **Step 4: 통과 확인** — `uv run pytest -q`, build, lint
- [ ] **Step 5: 커밋** — `휴식 버튼: 누르면 자리 비움으로 계산, 돌아오면 자동으로 끝 (#24)`

### Task 14: 다시 알리기와 환기 권고 '따름' 판정

**Files:**
- Modify: `backend/app/analysis/context.py` (`Recommender`, `InterventionConfig`), `backend/app/analysis/intervention.py` (`_followed`), `backend/app/config.py`, `backend/config/context.yaml`
- Test: `backend/tests/test_context_rules.py`, `backend/tests/test_intervention_rules.py`

**Interfaces:**
- Produces: `InterventionConfig.escalate_co2_ppm: float = 500`; `Recommender._issued_snapshot: dict[str, tuple[dict[IssueType, Severity], int | None]]`(행동 → 이슈별 심각도, CO2); `Recommender._cooldown(rule, escalated: bool)` — escalated면 배율 1
- [ ] **Step 1: 실패하는 테스트**
  - `test_escalation_ignores_multiplier_when_severity_rises`: 배율 4인 `ventilate`를 30분 뒤 CO2 caution→warning으로 → 다시 냄 (기본 쿨다운 30분 지남)
  - `test_escalation_by_co2_rise`: 같은 심각도에서 CO2가 +500 → 다시 냄, +400 → 안 냄
  - `test_escalation_keeps_global_cooldown`: 다른 권고를 5분 전에 냈으면 안 냄
  - `test_break_and_ventilate_followed_by_co2_drop_and_good_posture`: CO2 −100, 자세 good → followed; CO2만 떨어짐 → pending
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — `_issue`에서 스냅샷 저장, `_can_issue`에서 같은 행동 스냅샷과 현재 match 이슈를 비교.
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `권고: 무시 후 상황이 나빠지면 다시 알리기, 환기 권고 따름 판정 보완`

### Task 15: 권고 반응 버튼과 "왜?" 설명

**Files:**
- Modify: `backend/app/schemas.py` (`Recommendation.intervention_id`, `.separate_messages`, `InterventionResponseIn`, `InterventionRecord.user_response(_at)`), `backend/app/database/db.py` (열·이전·`set_intervention_response`), `backend/app/analysis/context.py` (`Recommender.done`, `.snooze`, `_snoozed`, `separate_messages`), `backend/app/analysis/intervention.py` (`IgnorePenalty.record`가 응답 반영), `backend/app/services/context.py`, `backend/app/api/routes.py`, `backend/config/context.yaml` (`snooze_min: 10`), `frontend/src/components/RecommendationBox.tsx`, `frontend/src/types.ts`
- Test: `backend/tests/test_context_rules.py`, `backend/tests/test_api.py`, `backend/tests/test_db_migration.py`

**Interfaces:**
- Produces: `POST /api/interventions/{id}/response` 본문 `{"response": "done"|"snooze"}` → 200 `InterventionRecord`, 없는 id 404; `Recommender.done(action, now)`, `Recommender.snooze(rule_id, until)`; `IgnorePenalty.record(action, outcome, user_response=None)` — done이면 followed로, snooze면 무시
- [ ] **Step 1: 실패하는 테스트** — `test_recommendation_has_intervention_id`, `test_done_hides_current_and_counts_followed_for_penalty`, `test_snooze_hides_then_reissues_after_10min_ignoring_cooldowns`, `test_snooze_higher_rule_wins`, `test_snooze_cleared_when_condition_gone`, `test_snoozed_not_counted_in_streak`, `test_separate_messages_listed_for_combined`(자세+CO2 → 메시지 2개), `test_response_404`, `test_migration_adds_user_response`
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** — 대시보드 권고 칸에 "했어요"·"10분 뒤에" 버튼(누르면 바로 refresh), "왜?" 펼치기에 이유·"따로 알렸다면 알림 N개"·규칙 id.
- [ ] **Step 4: 통과 확인** — pytest, build, lint, `scripts/check_dashboard.py`
- [ ] **Step 5: 커밋** — `권고: 했어요·10분 뒤에 버튼, 따로 알렸다면 몇 개였는지 설명`

### Task 16: 설정 화면 (여유가 있을 때)

**Files:**
- Create: `frontend/src/pages/SettingsPage.tsx`
- Modify: `backend/app/schemas.py` (`SettingsIn/Out`, `ControlOut.camera_mode/camera_interval_sec`), `backend/app/database/db.py` (`settings` 표), `backend/app/api/routes.py`, `backend/app/main.py`(시작 시 설정 적용), `backend/app/services/posture.py`·`analysis/posture.py`(규칙 값 바꾸기), `posture/__main__.py`(control의 카메라 설정 반영)
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Produces: `GET/PUT /api/settings` — `posture_warning_after_sec ∈ {30,60,120}`, `looking_down_caution_min ∈ {10,20,30}`, `camera_mode ∈ {continuous, interval} | null`, `camera_interval_sec ∈ {5,10,30}`; 다른 값 422
- [ ] **Step 1: 실패하는 테스트** — `test_settings_default_from_yaml`, `test_settings_put_applies_to_tracker`(60초로 바꾸면 45초 나쁜 자세가 good), `test_settings_invalid_422`, `test_settings_persist_after_restart`, `test_control_includes_camera_settings`
- [ ] **Step 2~5** — 구현, 확인, 커밋 `설정 화면: 경고 시간·아래 보기 허용 시간·카메라 모드`

---

## Phase D — 문서와 마무리

### Task 17: 문서 정리

**Files:** `PROJECT_GUIDE.md`, `docs/데이터형식.md`, `docs/specs/자세분석_프로세스.md`, `docs/specs/자세모델_데이터수집.md`(새로), `docs/specs/윈도우_확인목록.md`, `posture/README.md`, `README.md`, `docs/examples/posture_ok.json`(새 필드 예시 추가는 `posture_model.json`으로 따로)

- [ ] **Step 1** — PROJECT_GUIDE 2·3·7·8장을 설계 8장 목록대로 고친다. "딥러닝 모델은 쓰지 않는다" → "MediaPipe 점 좌표를 입력으로 받는 작은 신경망을 직접 학습한다. 규칙·로지스틱 회귀와 비교한다". 휴식 버튼과 회의 모드의 자리 판정 문장 수정.
- [ ] **Step 2** — 데이터형식 v1.1: 샘플 새 필드와 검증 규칙, control `break`, 권고 `intervention_id`·`separate_messages`, 반응 API, 설정 API, 자세 분석 로컬 서버(경로·이벤트 형식). `test_contract.py`가 예시 JSON을 검사하면 함께 갱신.
- [ ] **Step 3** — 자세모델_데이터수집.md: 준비물(맥북, 노트·펜), 실행 명령, 참가자 안내 순서, 끝난 뒤 확인(프레임 수), 학습 명령.
- [ ] **Step 4** — 윈도우_확인목록: 라이브 뷰(영상 켬/끔), 웹 기준값 등록, onnxruntime 설치·모델 판정, 휴식 버튼과 자동 종료, 포트 8001 방화벽 팝업.
- [ ] **Step 5** — `uv run pytest -q` (예시 JSON 검사 포함) 통과 후 커밋 `문서: 자세 모델·라이브 뷰·휴식 버튼 반영 (데이터형식 v1.1)`

### Task 18: 전체 확인

- [ ] **Step 1** — `uv run pytest -q` 전체 PASS, `npm run build`, `npm run lint` 오류 0
- [ ] **Step 2** — `uv run python scripts/run.py --mock` + `mock_posture.py --live`로 `scripts/check_dashboard.py`, `check_live.py`, `check_collect.py` 통과, 스크린샷 확인
- [ ] **Step 3** — 합성 데이터로 `python -m posture.train --data <tmp>` 끝까지 실행해 ONNX·보고서 생성 확인 (실제 모델 파일은 촬영 후 커밋)
- [ ] **Step 4** — 김도형에게 실제 카메라 확인 목록 전달 (라이브 뷰, 기준 자세 등록, 수집 1구간, 휴식 자동 종료)
