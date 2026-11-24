// 비밀이 아닌 설정값. Wi-Fi와 서버 주소는 secrets.h에 둔다.
#pragma once

#define DEVICE_ID "esp32-01"

// 측정·전송 주기 (docs/데이터형식.md 1번: 5~10초)
#define MEASURE_INTERVAL_MS 10000UL

// 핀 (docs/구매목록.md 배선표)
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22  // 조도·온습도·CO2 센서 셋이 같은 I2C 줄을 쓴다

// 서버 전송 제한 시간. 서버가 응답하지 않아도 측정 루프가 오래 멈추지 않게 짧게 둔다.
#define HTTP_TIMEOUT_MS 3000

// Wi-Fi가 끊겼을 때 다시 연결을 시도하는 간격
#define WIFI_RETRY_MS 15000UL

// CO2 센서(SCD4x) 스스로 회복 (2026-11-24). 전원이 잠깐 흔들려 센서가 다시 켜지면 측정이 멈춘 상태로 깨어나
// 새 값이 안 나온다. 이만큼 연속으로 값이 없으면 초기화를 다시 하고, 부팅 때 못 찾았으면 이 간격마다 다시 찾는다.
#define CO2_MISS_LIMIT 3           // 측정 3번(30초) 연속 값 없음 → 다시 시작
#define CO2_RETRY_MS 30000UL       // 못 찾은 센서를 다시 찾는 간격
