// 비밀이 아닌 설정값. Wi-Fi와 서버 주소는 secrets.h에 둔다.
#pragma once

#define DEVICE_ID "esp32-01"

// 측정·전송 주기 (docs/데이터형식.md 1번: 5~10초)
#define MEASURE_INTERVAL_MS 10000UL

// MH-Z19C는 전원을 켠 뒤 약 1분 동안 값이 안정되지 않는다. 이 동안은 co2_ppm을 null로 보낸다.
#define CO2_WARMUP_MS 60000UL

// 핀 (docs/구매목록.md 배선표)
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
#define PIN_CO2_RX 16  // ESP32 RX2 ← MH-Z19C TX
#define PIN_CO2_TX 17  // ESP32 TX2 → MH-Z19C RX

// 서버 전송 제한 시간. 서버가 응답하지 않아도 측정 루프가 오래 멈추지 않게 짧게 둔다.
#define HTTP_TIMEOUT_MS 3000

// Wi-Fi가 끊겼을 때 다시 연결을 시도하는 간격
#define WIFI_RETRY_MS 15000UL
