// WorkSense ESP32 센서 노드
//
// 뼈대 단계: 보드에 업로드되는지와 시리얼 출력만 확인한다.
// 다음 단계에서 순서대로 추가한다 (PROJECT_GUIDE.md 5장):
//   BH1750 → SHT31 → MH-Z19C → Wi-Fi → POST /api/sensors (docs/데이터형식.md 1번)

#include <Arduino.h>

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("[worksense] ESP32 started");
}

void loop() {
  Serial.printf("[worksense] uptime_ms=%lu\n", millis());
  delay(5000);
}
