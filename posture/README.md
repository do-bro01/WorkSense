# 자세 분석 프로세스

웹캠으로 얼굴과 어깨의 점을 찾아 특징값을 계산하고, 서버에 `POST /api/posture`로 보낸다 (형식은 `docs/데이터형식.md` 2번). 구현 명세는 [docs/specs/자세분석_프로세스.md](../docs/specs/자세분석_프로세스.md)다.

- 의존성은 별도 그룹이다. 저장소 루트에서 `uv sync --group posture`로 설치한다 (MediaPipe, OpenCV, scikit-learn).
- 서버 전송(M2) 전까지는 `scripts/mock_posture.py`가 대신 데이터를 보낸다.
- 지켜야 할 것: 원본 영상 저장 금지, 카메라 모드(계속 켜기 / 가끔 켜기), 맥·윈도우 둘 다 동작 (`PROJECT_GUIDE.md` 7장).

## 지금 있는 것 (M1: 정면 카메라 실험)

```bash
uv run python -m posture.download_models                    # MediaPipe 모델을 data/models/에 받는다 (처음 한 번)
uv run python -m posture.experiment --pose good --preview   # 한 자세를 30초 기록 → data/experiments/*.jsonl
uv run python -m posture.summarize data/experiments         # 자세별 통계 표 (마크다운)
```

- 자세: `good`(바른 자세), `closer`(화면에 다가가기), `neck_forward`(목만 빼기), `head_down`(고개 숙이기), `slouch`(상체 숙이기)
- `--preview`는 점을 그린 창을 띄우기만 하고 저장하지 않는다. `q`로 일찍 멈춘다.
- 결과와 해석은 명세 6장 "M1 결과"에 있다.

| 파일 | 내용 |
| --- | --- |
| `features.py` | 랜드마크 → 절대 특징값. 순수 함수라 카메라 없이 테스트한다 |
| `landmarks.py` | 프레임 → MediaPipe Pose·Face → 필요한 점만 픽셀 좌표로 |
| `camera.py` | 웹캠 열기·읽기·닫기. OS별 처리는 여기에만 둔다 |
| `experiment.py`, `summarize.py`, `poses.py` | M1 실험 기록과 표 만들기 |
| `download_models.py` | 모델 받기 |

## 알아 둘 것

- **윈도우에서 화면이 검게만 나오면** 카메라 가림막이나 카메라 끄기 키, 윈도우 카메라 권한을 확인한다. 카메라는 열리지만 프레임이 전부 검은색으로 들어온다.
- 윈도우 MediaPipe는 한글이 든 경로의 모델 파일을 열지 못해서, `landmarks.py`가 경로 대신 파일 내용을 넘긴다.
