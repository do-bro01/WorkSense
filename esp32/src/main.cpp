// WorkSense ESP32 센서 노드
//
// 10초마다 CO2(MH-Z19C), 온습도(SHT31), 조도(BH1750)를 읽어 서버의 POST /api/sensors로 보낸다.
// 형식은 docs/데이터형식.md 1번, 동작 원칙은 PROJECT_GUIDE.md 5장을 따른다.
//
// - 센서 하나가 없거나 읽기에 실패해도 멈추지 않고 그 값만 null로 보낸다.
// - 전송이 실패하거나 Wi-Fi가 끊겨도 측정은 계속하고, 정해진 간격으로 다시 연결한다.
// - 시각은 보내지 않는다. 서버가 받은 시각을 기록한다.

#include <Arduino.h>
#include <ArduinoJson.h>
#include <BH1750.h>
#include <HTTPClient.h>
#include <MHZ19.h>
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
MHZ19 co2Sensor;
HardwareSerial co2Serial(2);

bool hasLight = false;
bool hasSht31 = false;
bool hasCo2 = false;

unsigned long lastMeasureMs = 0;
unsigned long lastWifiTryMs = 0;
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

void initSensors() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);

  hasLight = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE);
  Serial.printf("[sensor] BH1750 %s\n", hasLight ? "OK" : "없음 (I2C 0x23 확인)");

  hasSht31 = sht31.begin(0x44);
  Serial.printf("[sensor] SHT31 %s\n", hasSht31 ? "OK" : "없음 (I2C 0x44 확인)");

  co2Serial.begin(9600, SERIAL_8N1, PIN_CO2_RX, PIN_CO2_TX);
  co2Sensor.begin(co2Serial);
  // 응답이 오면 연결된 것으로 본다. 예열 중에도 버전 정보는 읽힌다.
  char version[4] = {0};
  co2Sensor.getVersion(version);
  hasCo2 = co2Sensor.errorCode == RESULT_OK;
  Serial.printf("[sensor] MH-Z19C %s\n", hasCo2 ? "OK (예열 1분)" : "응답 없음 (5V, TX/RX 교차 확인)");
}

Reading measure() {
  Reading r{};

  if (hasCo2 && millis() >= CO2_WARMUP_MS) {
    int ppm = co2Sensor.getCO2();
    r.co2Ok = co2Sensor.errorCode == RESULT_OK && ppm > 0;
    r.co2Ppm = ppm;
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
    Serial.printf("[http] 202 %s\n", body.c_str());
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
  connectWifi();
}

void loop() {
  unsigned long now = millis();

  if (WiFi.status() != WL_CONNECTED && now - lastWifiTryMs >= WIFI_RETRY_MS) {
    WiFi.disconnect();
    connectWifi();
  }

  if (now - lastMeasureMs >= MEASURE_INTERVAL_MS) {
    lastMeasureMs = now;
    send(toJson(measure()));
  }

  delay(10);
}
