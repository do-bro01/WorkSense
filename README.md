# WorkSense

노트북 앞에서 오래 작업하는 사람의 자세, 실내 공기, 작업 시간을 함께 보고 지금 해야 할 행동 하나를 알려주는 개인 작업환경 관리 시스템이다. 19조 김도형, 이동규.

![CI](https://github.com/do-bro01/WorkSense/actions/workflows/ci.yml/badge.svg)

![실제 화면: 권고가 나온 대시보드](docs/figures/fig4_실제화면_권고.png)

## 한눈에 보기

- **무엇을:** 웹캠 자세(MediaPipe 점 좌표 + 직접 학습한 신경망), ESP32 센서(CO2·온습도·조도), 작업 시간을 FastAPI 서버의 규칙 엔진이 묶어 "지금 할 행동 하나"를 권고한다. 알림을 여러 개 쏟아내지 않고, 신호를 합쳐 하나로 줄이는 것이 핵심이다.
- **기술:** Python 3.12, FastAPI, Pydantic, SQLite, PyTorch → ONNX(onnxruntime), scikit-learn, React + Vite + TypeScript, ESP32(PlatformIO)
- **테스트:** pytest 자동 테스트 463개(2026-11-24 기준), GitHub Actions에서 서버 테스트와 대시보드 빌드를 돌린다.

![시스템 구성도](docs/figures/fig3_시스템구성도.png)

## 결과 (자세 모델)

참가자 20명(맥 12명, 다른 노트북 8명), 학습 프레임 28,068개. 같은 사람이 학습과 시험에 섞이지 않도록 참가자 단위로 한 명씩 빼고 시험했다(LOSO). 따로 적지 않은 값은 시드 3개 평균이다.

| 방식 | 나쁜 자세 F1 |
| --- | --- |
| 규칙(각도 임계값) | 0.24 |
| 로지스틱 회귀 | 0.75 (시드 1회) |
| 신경망, 프레임 단위 | **0.80** (79.7 ± 0.7%) |
| 신경망, 5초 묶음 | **0.82** (82.2 ± 1.2%) |

- 필기하느라 아래를 보는 자세를 거북목으로 잘못 잡는 비율: 규칙 81% → 신경망 1.3%
- **한계:** 맥 데이터로만 학습하고 다른 노트북에서 시험하면 나쁜 자세 F1이 0.53으로 떨어졌다. 두 노트북 데이터를 함께 학습하면 다른 노트북 참가자도 0.79였다. 설정(하이퍼파라미터)을 고른 참가자와 성능을 보고한 참가자가 같아서 위 숫자는 조금 낙관적일 수 있다.
- **아직 측정하지 않은 것:** 실제 사용에서 알림 수가 얼마나 줄었는지(목표 30%)는 측정하지 못했다.

숫자 출처: [docs/specs/자세모델_실험.md](docs/specs/자세모델_실험.md), [docs/presentation/학술회/05_WorkSense_수치출처.md](docs/presentation/학술회/05_WorkSense_수치출처.md)

## 기술적으로 고민한 점

- **시간을 주입받는 판단 로직:** 분석 코드는 현재 시각을 직접 읽지 않고 인자로 받는다. 그래서 "120초 이상 지속" 같은 규칙을 가짜 시계로 결정적으로 테스트하고, 기록 재생 때는 배속 시계로 같은 규칙을 그대로 쓴다.
- **엄격한 데이터 계약:** Pydantic 스키마가 모르는 키와 시간대 없는 시각을 거부하고, `docs/examples/*.json` 예시를 테스트로 검증해 문서와 코드가 어긋나지 않게 했다.
- **안전한 후퇴:** 학습한 모델의 입력 형식이 맞지 않으면 규칙 판정으로 돌아가고, 서버나 카메라가 끊겨도 각 프로세스가 계속 동작한다.
- **로컬 서버 보안:** 자세 라이브 뷰 서버는 Host·Origin 검사로 CSRF와 DNS 리바인딩을 막고, 영상은 저장하지 않고 점 좌표만 저장한다.

<!-- TODO(김도형): 팀원별 역할을 적어 주세요. 예: 김도형 - 서버·규칙 엔진·자세 모델, 이동규 - ... -->

## 문서

- 무엇을 왜 만드는지: [docs/기획서/기획서_v2.md](docs/기획서/기획서_v2.md)
- 확정된 결정과 개발 규칙: [PROJECT_GUIDE.md](PROJECT_GUIDE.md), [CLAUDE.md](CLAUDE.md)
- 모듈 간 데이터 형식: [docs/데이터형식.md](docs/데이터형식.md)
- 최종 발표 자료: [docs/presentation/학술회/05_WorkSense.pdf](docs/presentation/학술회/05_WorkSense.pdf)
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
