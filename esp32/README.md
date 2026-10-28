# ESP32 센서 노드

PlatformIO(Arduino 프레임워크) 프로젝트다. VS Code의 PlatformIO 확장으로 이 `esp32/` 폴더를 연다.

1. `include/secrets.example.h`를 `include/secrets.h`로 복사하고 Wi-Fi와 서버 주소를 채운다. `secrets.h`는 커밋하지 않는다.
2. 보드를 USB(데이터 케이블)로 연결하고 PlatformIO의 Upload, Monitor를 실행한다.
3. 시리얼 모니터(115200)에 `[worksense] ESP32 started`가 나오면 업로드 성공이다.

배선과 부품은 `docs/구매목록.md`, 연결 순서는 `PROJECT_GUIDE.md` 5장, 전송 형식은 `docs/데이터형식.md` 1번을 따른다.
