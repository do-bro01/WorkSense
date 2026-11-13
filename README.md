# WorkSense

노트북 앞에서 오래 작업하는 사람의 자세, 실내 공기, 작업 시간을 함께 보고 지금 해야 할 행동 하나를 알려주는 개인 작업환경 관리 시스템이다. 19조 김도형, 이동규.

- 무엇을 왜 만드는지: [docs/기획서/기획서_v2.md](docs/기획서/기획서_v2.md)
- 확정된 결정과 개발 규칙: [PROJECT_GUIDE.md](PROJECT_GUIDE.md), [CLAUDE.md](CLAUDE.md)
- 모듈 간 데이터 형식: [docs/데이터형식.md](docs/데이터형식.md)

## 폴더

| 폴더 | 내용 |
| --- | --- |
| `backend/` | FastAPI 서버 (Python) |
| `posture/` | 웹캠 자세 분석 프로세스, 라이브 뷰 서버, 자세 모델 학습·실행 |
| `frontend/` | React + Vite 대시보드 |
| `esp32/` | ESP32 펌웨어 (PlatformIO) |
| `scripts/` | 실행 스크립트, 가짜 센서·자세 데이터 |
| `docs/` | 기획서, 발표 자료, 그림, 데이터 형식, 구매 목록 |

## 처음 설정

필요한 버전은 Python 3.12, Node 24다. 설치 방법은 [CLAUDE.md](CLAUDE.md)에 맥과 윈도우로 나눠 적었다.

```bash
uv sync                      # Python 의존성 (.venv 생성)
cd frontend && npm install   # 대시보드 의존성
cd ..
cp .env.example .env         # 윈도우 PowerShell: Copy-Item .env.example .env
```

웹캠 자세 분석을 쓰려면 `uv sync --group posture`로 MediaPipe, OpenCV, onnxruntime을 추가로 설치한다. 자세 모델을 학습할 때만 `uv sync --group posture --group train`(PyTorch)을 쓴다.

## 실행

```bash
uv run python scripts/run.py --mock   # 서버 + 대시보드 + 가짜 센서·자세 데이터
uv run python scripts/run.py          # 서버 + 대시보드만
```

- 기록 재생 (발표용): `uv run python scripts/run.py --replay data/recordings/파일.jsonl --speed 10`. 재생 전용 DB(`data/replay.db`)를 새로 만들고, 대시보드에 "기록 재생 중"이 표시된다. 기록은 `uv run python scripts/export_recording.py --last-minutes 120`으로 만든다.
- 대시보드: http://localhost:5173 (메뉴: 대시보드 / 자세 보기 / 데이터 수집 / 설정)
- 자세 보기: 웹캠에서 찾은 얼굴·어깨 점과 모델 판정을 실시간으로 본다. 처음이면 여기서 "기준 자세 등록"을 누른다
- 자세 모델 데이터 수집과 학습: [docs/specs/자세모델_데이터수집.md](docs/specs/자세모델_데이터수집.md)
- API 자동 문서: http://localhost:8000/docs
- 데이터는 `data/worksense.db`(SQLite)에 저장된다. 지우면 처음 상태로 돌아간다. 위치는 `.env`의 `WORKSENSE_DB_PATH`로 바꿀 수 있다.
- 서버만 따로 켤 때: `uv run uvicorn backend.app.main:create_app --factory --port 8000` (이 방법은 `.env`를 읽지 않는다. `.env`는 `run.py`가 읽는다)
- Ctrl+C로 전부 종료한다.

## 테스트

```bash
uv run --group posture --group train pytest   # 서버, 데이터 형식, 자세 분석·학습 (그룹이 없으면 해당 테스트는 건너뛴다)
cd frontend && npm run build  # 대시보드 타입 검사와 빌드
```

대시보드 화면 확인 (서버와 대시보드를 켠 상태에서, 설치된 Chrome 사용):

```bash
uv run python scripts/check_dashboard.py --screenshot data/dashboard.png
```

주요 칸이 보이는지와 브라우저 콘솔 오류가 없는지 확인한다. `--control`(회의 모드·휴식), `--respond`(권고 반응 버튼, 권고가 나와야 함), `--settings`(설정 화면)를 붙일 수 있다. `scripts/check_live.py`(자세 보기)와 `scripts/check_collect.py`(데이터 수집)는 `run.py --mock`의 가짜 라이브 뷰로 확인한다. Chrome이 없으면 `uv run playwright install chromium` 후 `--bundled`를 붙인다.
