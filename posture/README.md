# 자세 분석 프로세스

웹캠으로 얼굴과 어깨의 점을 찾아 특징값을 계산하고, 학습한 자세 모델이 있으면 자세 4가지를 분류해 서버에 `POST /api/posture`로 보낸다 (형식은 `docs/데이터형식.md` 2번, v1.4). 대시보드 "자세 보기"·"데이터 수집"을 위한 라이브 뷰 서버(127.0.0.1:8001)도 띄운다. 구현 명세는 [docs/specs/자세분석_프로세스.md](../docs/specs/자세분석_프로세스.md)다.

- 의존성은 별도 그룹이다. 저장소 루트에서 `uv sync --group posture`로 설치한다 (MediaPipe, OpenCV, scikit-learn, onnxruntime). 모델을 학습할 때만 `--group train`(PyTorch, onnx)을 더한다.
- 모델 파일은 처음 실행할 때 `data/models/`에 자동으로 받는다.
- 지켜야 할 것: 원본 영상 저장 금지, 카메라 모드(계속 켜기 / 가끔 켜기), 맥·윈도우 둘 다 동작 (`PROJECT_GUIDE.md` 7장).

## 실행

```bash
uv run python scripts/run.py                  # 서버 + 대시보드 + 자세 분석
```

- 기준값이 없으면 대시보드 **자세 보기 → 기준 자세 등록**을 누른다 (5초 준비 + 30초). 터미널에서 `uv run python -m posture.calibrate`도 된다.

- 등록하면 자세 분석이 다음 전송 때 새 기준값을 받아 카메라를 켜고, 대시보드 자세 카드에 실제 값이 나온다.
- **calibration은 평소 작업 거리에서, 화면을 정면으로 보며** 한다. 미리보기를 보려고 다가가거나 키보드를 내려다본 채 등록하면 평소 자세가 "머리 내려감"으로 판정된다.
- 따로 띄울 때: `uv run python -m posture --preview` (점을 그린 창, 저장 안 함). `--rate`, `--camera`, `--backend`, `--url`을 바꿀 수 있다.
- calibration은 카메라를 못 열거나 서버가 없으면 안내 문구를 출력하고 종료 코드 1로 끝난다.

## 카메라 모드와 일시정지 (M3)

```bash
uv run python -m posture --mode interval --interval 10   # 가끔 켜기 (윈도우 기본). 간격 5 / 10 / 30초
uv run python -m posture --mode continuous               # 계속 켜기 (맥 기본)
```

- **가끔 켜기:** 간격마다 카메라를 열고, 처음 1초는 버리고, 5장을 분석해 중앙값 하나를 보낸 뒤 닫는다. 5장 중 얼굴을 찾은 게 절반 미만이면 "사람 없음". `--verbose`면 열 때마다 출력한다.
- **일시정지:** `GET /api/control`을 5초마다(가끔 켜기는 열기 전에도) 읽는다. 대시보드 일시정지(회의·사용자)나 화면 잠금이면 카메라를 닫고 5초마다 `paused`를 보낸다. 일시정지 이유가 화면 잠금보다 먼저다. 풀리면 다시 분석한다. 서버를 못 읽으면 평소처럼 분석한다.
- **카메라를 못 열거나 도중에 잃으면** `camera_unavailable`을 보내고 60초마다 다시 연다. 기다리는 동안에도 일시정지는 5초 안에 반영된다. 프로세스는 끝나지 않는다.
- 줌·팀즈를 쓸 때는 대시보드에서 회의 모드를 켠다.

## 라이브 뷰, 데이터 수집, 자세 모델 (2026-11-13)

- **라이브 뷰** (`live.py`): `--live-port`(기본 8001, 0이면 끔). 대시보드가 SSE로 점 좌표·특징값·모델 확률을 받는다. "영상 보기"를 켠 연결에만 JPEG를 보낸다. 시청자가 있으면 계속 켜기로 초당 최대 8회 분석하고, 서버 전송 간격은 원래 모드대로 지킨다. 화면에는 얼굴 점·윤곽과, 어깨가 보이면 MediaPipe Pose가 잡은 귀·어깨·(보이면) 팔꿈치·손목·골반 점과 공식 연결선만 그린다. Pose에는 목·척추 점이 없다 (`frontend/src/live/LiveCanvas.tsx`, 2026-11-16).
- **데이터 수집** (`dataset.py`): 대시보드 "데이터 수집"이 `/record/start`·`/record/stop`을 부르면 그 사이 프레임의 점 좌표를 `data/dataset/`에 쓴다. 같은 자세를 다시 찍으면 예전 파일을 바꾸고, `/record/progress`로 저장된 구간을 알려 준다. 진행 방법은 [자세모델_데이터수집.md](../docs/specs/자세모델_데이터수집.md).
- **학습** (`train.py`): `uv run --group posture --group train python -m posture.train` → 평가 보고서 `docs/specs/자세모델_평가.md`, 모델 `posture/model/`.
- **학습 실험** (`tune.py`): `uv run --group posture --group train python -m posture.tune` → 최적화 함수·드롭아웃·배치 정규화·은닉층·데이터 증강을 비교해 설정을 고른다 (시드 3개, 맥 기준 30분~2시간). 보고서 `docs/specs/자세모델_실험.md`, 그림·숫자 `docs/figures/model/`.
- **고른 설정으로 최종 모델**: `uv run --group posture --group train python -m posture.train --config docs/figures/model/results.json`. 추가 평가(화면 각도 구간, 얼굴 모델만, 노트북별)는 `uv run python scripts/posture_eval_extra.py`.
- **실행** (`classifier.py`): `posture/model/`에 모델이 있고 입력 버전이 맞으면 읽어 쓴다. 없으면 시작할 때 "규칙으로 판정합니다"를 출력하고 지금처럼 특징값만 보낸다.
- **휴식** (`break_watch.py`): 대시보드 "휴식"이면 10초마다 카메라를 잠깐 열어 사람만 확인한다. 떠났다가 돌아와 2번 보이면 휴식을 끝낸다.
- 화면 확인 (가짜 라이브 뷰 포함): `uv run python scripts/run.py --mock` 후 `scripts/check_live.py`, `scripts/check_collect.py`.

## M1 실험 도구

```bash
uv run python -m posture.experiment --pose good --preview   # 한 자세를 30초 기록 → data/experiments/*.jsonl
uv run python -m posture.summarize data/experiments         # 자세별 통계 표 (마크다운)
```

자세: `good`, `closer`, `neck_forward`, `head_down`, `slouch`. 결과와 해석은 명세 6장 "M1 결과"에 있다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `__main__.py` | 자세 분석 프로세스: 기준값 받기 → 모드별 분석 → 전송. 일시정지·카메라 실패 처리 |
| `modes.py` | 기본 모드, 일시정지 이유, 가끔 켜기 중앙값. 순수 함수 |
| `calibrate.py` | 바른 자세 기준값 등록 |
| `features.py` | 랜드마크 → 절대 특징값 → 기준 대비 비율·차이, 기준값(중앙값). 순수 함수 |
| `sample.py` | 서버로 보내는 샘플 만들기. 순수 함수 |
| `client.py` | 서버 API 호출 |
| `loop.py` | 카메라를 읽으며 초당 1~2회만 분석, 가끔 켜기 한 번(`burst`) |
| `landmarks.py` | 프레임 → MediaPipe Pose·Face → 필요한 점만 픽셀 좌표로 |
| `camera.py` | 웹캠 열기·읽기·닫기. OS별 처리는 여기에만 둔다 |
| `preview.py` | 개발용 미리보기 창 |
| `experiment.py`, `summarize.py`, `poses.py` | M1 실험 기록과 표 |
| `download_models.py` | MediaPipe 모델 받기 |
| `live.py` | 라이브 뷰 서버(SSE), 수집 구간 시작·끝, 웹 기준값 요청 |
| `calibration_job.py` | 웹 기준값 등록 진행, 서버 전송 간격 |
| `dataset.py` | 수집 파일 쓰기·읽기 (점 좌표와 라벨만) |
| `model_input.py` | 점 좌표 → 모델 입력 (학습과 실행이 같이 쓴다) |
| `train.py` | 학습·평가 (규칙 / 로지스틱 회귀 / 신경망) → ONNX |
| `tune.py` | 학습 실험 (수업 기법 비교, 설정 고르기, 학습 곡선, 다른 노트북 시험) |
| `augment.py` | 학습용 데이터 증강 (점 회전, 점 잡음, 기준 흔들기) |
| `classifier.py` | ONNX 모델 실행 (onnxruntime) |
| `break_watch.py` | 휴식 중 돌아왔는지 판단 |
| `model/` | 학습한 모델 (`posture_face.onnx`, `posture_face_shoulder.onnx`, `meta.json`). 수집 후 만든다 |

## 알아 둘 것

- **윈도우에서 화면이 검게만 나오면** 카메라 가림막, 카메라 끄기 키, 윈도우 카메라 권한을 확인한다. 카메라는 열리지만 프레임이 전부 검게 들어온다. 실행 중 이걸 감지하면 안내 문구를 한 번 출력한다.
- **맥에서 카메라가 안 열리면** 시스템 설정 → 개인정보 보호 및 보안 → 카메라에서 실행한 앱(터미널 또는 VS Code)을 켠다.
- **윈도우에서 두 프로그램이 카메라를 같이 열면, 먼저 연 쪽은 프레임을 못 받는다** (이동규 노트북에서 확인). 그래서 calibration을 하는 30초 동안 자세 분석은 "사람 없음"을 보낸다. 끝나면 다시 정상으로 돌아온다.
- 윈도우 MediaPipe는 한글이 든 경로의 모델 파일을 열지 못해서, `landmarks.py`가 경로 대신 파일 내용을 넘긴다.
