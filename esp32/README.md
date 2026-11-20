# ESP32 센서 노드

10초마다 CO2(SCD40·SCD41), 온습도(SHT31), 조도(BH1750)를 읽어 서버의 `POST /api/sensors`로 보낸다. 형식은 `docs/데이터형식.md` 1번, 배선은 `docs/구매목록.md`, 연결 순서는 `PROJECT_GUIDE.md` 5장을 따른다.

## 처음 설정

1. VS Code에 PlatformIO 확장을 설치하고 이 `esp32/` 폴더를 연다.
2. `include/secrets.example.h`를 `include/secrets.h`로 복사하고 Wi-Fi(휴대폰 핫스팟)와 서버 주소를 채운다. `secrets.h`는 커밋하지 않는다.
   - 서버 주소는 노트북이 핫스팟에 연결됐을 때의 IP다. 맥: `ipconfig getifaddr en0`, 윈도우: `ipconfig`
   - 서버는 다른 기기에서 접속할 수 있게 `--host 0.0.0.0`으로 켜야 한다 (아래 참고)
3. 보드를 USB(데이터 케이블)로 연결하고 Upload, Monitor(115200)를 실행한다.

터미널에서는 `uvx --from platformio pio run -t upload -t monitor`로도 된다.

## 동작

| 상황 | 처리 |
| --- | --- |
| 센서가 없거나 읽기 실패 | 멈추지 않고 그 값만 `null`로 보낸다. 부팅 로그에 센서별 OK / 없음이 나온다 |
| 부팅 | I2C에 응답한 주소를 찍는다 (`[i2c] 응답한 주소: 0x23 0x44 0x62`). 세 개가 다 보여야 배선이 맞다 |
| 측정할 때마다 | 보낼 JSON을 `[measure] {...}`로 찍는다. Wi-Fi가 없어도 USB 시리얼로 값을 확인할 수 있다 |
| 전원 켠 뒤 약 5초 | SCD4x 첫 값이 나오기 전이라 `co2_ppm`은 `null` |
| 전송 실패 | 측정은 계속한다. 로그의 음수 코드는 연결 실패(주소·핫스팟 확인), 422는 형식 오류 |
| Wi-Fi 끊김 | 15초마다 다시 연결을 시도한다 |

주기, 핀, 제한 시간은 `include/config.h`에 있다.

## 서버를 다른 기기에서 접속 가능하게 켜기

`scripts/run.py`는 노트북 안(127.0.0.1)에서만 접속되게 서버를 켠다. ESP32를 연결할 때는 서버만 따로 이렇게 켠다.

```bash
uv run uvicorn backend.app.main:create_app --factory --host 0.0.0.0 --port 8000
```

## 확인한 것

- 2026-11-20 SCD4x로 바꾼 펌웨어는 윈도우에서 **빌드까지만 확인했다** (플래시 33%). 윈도우 노트북에서는 업로드가 실패해서 맥에서 올린 뒤 부팅 로그의 `[i2c]`와 `[sensor] SCD4x` 줄로 확인한다.
- 센서가 도착하기 전이라 **빌드까지만 확인했다** (`pio run` 성공, 플래시 37%). 업로드와 센서 동작은 부품 도착 후 `docs/구매목록.md` 순서로 하나씩 확인한다.
