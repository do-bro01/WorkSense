// WorkSense ESP32 센서 노드
//
// 10초마다 CO2(SCD40·SCD41), 온습도(SHT31), 조도(BH1750)를 읽어 서버의 POST /api/sensors로 보낸다.
// 형식은 docs/데이터형식.md 1번, 동작 원칙은 PROJECT_GUIDE.md 5장을 따른다.
//
// - 센서 하나가 없거나 읽기에 실패해도 멈추지 않고 그 값만 null로 보낸다.
// - 전송이 실패하거나 Wi-Fi가 끊겨도 측정은 계속하고, 정해진 간격으로 다시 연결한다.
// - 시각은 보내지 않는다. 서버가 받은 시각을 기록한다.
// - Wi-Fi가 없어도 배선을 확인할 수 있게, 부팅 때 I2C 장치 목록과 매번 측정값을 시리얼에 찍는다.

#include <Arduino.h>
#include <ArduinoJson.h>
#include <BH1750.h>
#include <HTTPClient.h>
#include <SensirionI2cScd4x.h>
#include <WiFi.h>
#include <Wire.h>

#include <Adafruit_SHT31.h>

#include "config.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
// secrets.h가 없으면 예시 값으로 빌드만 된다. 실제로 쓰려면 secrets.example.h를 복사해 채운다.
#warning "include/secrets.h가 없어 secrets.example.h의 예시 값으로 빌드합니다"
#include "secrets.example.h"
#endif

namespace {

BH1750 lightMeter;
Adafruit_SHT31 sht31;
SensirionI2cScd4x co2Sensor;

bool hasLight = false;
bool hasSht31 = false;
bool hasCo2 = false;

unsigned long lastMeasureMs = 0;
unsigned long lastWifiTryMs = 0;
unsigned long lastCo2InitMs = 0;
int co2Miss = 0;  // CO2 값이 연속으로 없던 측정 횟수
unsigned long sendFail = 0;

struct Reading {
  bool co2Ok;
  int co2Ppm;
  bool tempOk;
  float temperatureC;
  bool humidityOk;
  float humidityPct;
  bool lightOk;
  float lux;
};

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("[wifi] %s 연결 시도\n", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiTryMs = millis();
}

// CO2 센서를 처음부터 다시 시작한다 (약 0.6초 걸림). 부팅 때와 스스로 회복할 때 쓴다.
// 전원을 끄지 않고 리셋하면 센서가 이전 측정을 계속하고 있어서, 멈춘 뒤 다시 시작한다
bool initCo2() {
  lastCo2InitMs = millis();
  co2Miss = 0;
  co2Sensor.wakeUp();
  co2Sensor.stopPeriodicMeasurement();
  co2Sensor.reinit();
  uint64_t serialNo = 0;
  return co2Sensor.getSerialNumber(serialNo) == 0 && co2Sensor.startPeriodicMeasurement() == 0;
}

void initSensors() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);

  hasLight = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE);
  Serial.printf("[sensor] BH1750 %s\n", hasLight ? "OK" : "없음 (I2C 0x23 확인)");

  hasSht31 = sht31.begin(0x44);
  Serial.printf("[sensor] SHT31 %s\n", hasSht31 ? "OK" : "없음 (I2C 0x44 확인)");

  co2Sensor.begin(Wire, SCD41_I2C_ADDR_62);
  hasCo2 = initCo2();
  Serial.printf("[sensor] SCD4x %s\n", hasCo2 ? "OK (첫 값까지 약 5초)" : "없음 (I2C 0x62, VCC 3V3 확인)");
}

// 부팅 때 I2C에 응답하는 주소를 모두 찍는다. 0x23 조도, 0x44 온습도, 0x62 CO2가 보여야 한다.
void scanI2c() {
  String found;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) found += String(" 0x") + String(addr, HEX);
  }
  Serial.printf("[i2c] 응답한 주소:%s\n", found.length() ? found.c_str() : " 없음 (SDA 21, SCL 22, 전원 확인)");
}

Reading measure() {
  Reading r{};

  if (hasCo2) {
    // 센서는 5초마다 새 값을 만든다. 아직 없으면 이번 값은 null로 보낸다.
    bool ready = false;
    uint16_t ppm = 0;
    float t = 0, h = 0;  // SCD4x도 온습도를 재지만 온습도는 SHT31 값을 쓴다
    if (co2Sensor.getDataReadyStatus(ready) == 0 && ready && co2Sensor.readMeasurement(ppm, t, h) == 0) {
      r.co2Ok = ppm > 0;
      r.co2Ppm = ppm;
    }
    // 센서는 5초마다 값을 만드는데 10초 간격 측정에서 연속으로 없으면 멈춘 것이다 (전원이 흔들려 다시 켜진 경우 등)
    co2Miss = r.co2Ok ? 0 : co2Miss + 1;
    if (co2Miss >= CO2_MISS_LIMIT) {
      Serial.printf("[sensor] SCD4x 값이 %d번 연속 없음, 다시 시작\n", CO2_MISS_LIMIT);
      hasCo2 = initCo2();
      Serial.printf("[sensor] SCD4x %s\n", hasCo2 ? "다시 시작함" : "응답 없음, 30초마다 다시 찾음");
    }
  } else if (millis() - lastCo2InitMs >= CO2_RETRY_MS) {
    // 부팅 때 못 찾았거나 회복에 실패한 센서를 다시 찾는다 (나중에 꽂아도 잡힌다)
    hasCo2 = initCo2();
    if (hasCo2) Serial.println("[sensor] SCD4x 다시 찾음 (첫 값까지 약 5초)");
  }
  if (hasSht31) {
    float t = sht31.readTemperature();
    float h = sht31.readHumidity();
    r.tempOk = !isnan(t);
    r.temperatureC = t;
    r.humidityOk = !isnan(h);
    r.humidityPct = h;
  }
  if (hasLight) {
    float lux = lightMeter.readLightLevel();
    r.lightOk = lux >= 0;  // 읽기 실패 시 음수를 돌려준다
    r.lux = lux;
  }
  return r;
}

String toJson(const Reading& r) {
  JsonDocument doc;
  doc["device_id"] = DEVICE_ID;
  // 측정에 실패한 값은 키를 빼지 않고 null로 보낸다 (docs/데이터형식.md 공통 규칙)
  if (r.co2Ok) doc["co2_ppm"] = r.co2Ppm; else doc["co2_ppm"] = nullptr;
  if (r.tempOk) doc["temperature_c"] = roundf(r.temperatureC * 10) / 10; else doc["temperature_c"] = nullptr;
  if (r.humidityOk) doc["humidity_pct"] = roundf(r.humidityPct * 10) / 10; else doc["humidity_pct"] = nullptr;
  if (r.lightOk) doc["illuminance_lux"] = roundf(r.lux * 10) / 10; else doc["illuminance_lux"] = nullptr;
  doc["uptime_ms"] = millis();
  String body;
  serializeJson(doc, body);
  return body;
}

void send(const String& body) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[http] Wi-Fi 끊김, 이번 값은 보내지 않음");
    return;
  }
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(WORKSENSE_API_URL) + "/api/sensors");
  http.addHeader("Content-Type", "application/json");
  int code = http.POST(body);
  if (code == 202) {
    Serial.println("[http] 202");
  } else {
    sendFail++;
    // 음수는 연결 실패(서버 주소·핫스팟 확인), 422는 형식 오류(docs/데이터형식.md 확인)
    Serial.printf("[http] 실패 %d (누적 %lu) %s\n", code, sendFail, code > 0 ? http.getString().c_str() : "");
  }
  http.end();
}

}  // namespace

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("[worksense] ESP32 started");
  initSensors();
  scanI2c();
  connectWifi();
}

void loop() {
  unsigned long now = millis();

  if (WiFi.status() != WL_CONNECTED && now - lastWifiTryMs >= WIFI_RETRY_MS) {
    WiFi.disconnect();
    connectWifi();
  }

#ifdef CO2_SELFTEST
  // 회복 기능 시험용 빌드 (PLATFORMIO_BUILD_FLAGS=-DCO2_SELFTEST): 25초에 센서 측정을 멈춰 전원이 흔들린 상황을 만든다
  static bool stopped = false;
  if (!stopped && now > 25000) {
    stopped = true;
    co2Sensor.stopPeriodicMeasurement();
    Serial.println("[test] SCD4x 측정을 멈춤 (회복 시험)");
  }
#endif

  if (now - lastMeasureMs >= MEASURE_INTERVAL_MS) {
    lastMeasureMs = now;
    String body = toJson(measure());
    Serial.printf("[measure] %s\n", body.c_str());
    send(body);
  }

  delay(10);
}
