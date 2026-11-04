# 자세 분석 프로세스

웹캠으로 얼굴과 어깨의 점을 찾아 특징값을 계산하고, 서버에 `POST /api/posture`로 보낸다 (형식은 `docs/데이터형식.md` 2번).

- 의존성은 별도 그룹이다. 저장소 루트에서 `uv sync --group posture`로 설치한다 (MediaPipe, OpenCV, scikit-learn).
- **구현 명세: [docs/specs/자세분석_프로세스.md](../docs/specs/자세분석_프로세스.md).** 단계(M1~M4), 서버 형식, 특징값 정의, 완료 확인 방법이 있다.
- 완성되기 전까지는 `scripts/mock_posture.py`가 대신 데이터를 보낸다.
- 지켜야 할 것: 원본 영상 저장 금지, 카메라 모드(계속 켜기 / 가끔 켜기), 맥·윈도우 둘 다 동작 (`PROJECT_GUIDE.md` 7장).
