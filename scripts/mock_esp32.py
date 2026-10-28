"""가짜 ESP32. 실제 센서 대신 docs/데이터형식.md 1번 형식으로 측정값을 보낸다.

    uv run python scripts/mock_esp32.py --interval 5

CO2는 서서히 오르다가 가끔 환기한 것처럼 떨어진다. 처음 두 번은 예열 중처럼 co2_ppm을 null로 보낸다.
"""

import argparse
import os
import random
import time

import httpx

DEFAULT_URL = os.environ.get("WORKSENSE_API_URL", "http://127.0.0.1:8000")


def main() -> None:
    parser = argparse.ArgumentParser(description="가짜 ESP32 센서")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    parser.add_argument("--interval", type=float, default=5.0, help="전송 간격(초)")
    parser.add_argument("--count", type=int, default=0, help="보낼 횟수 (0이면 계속)")
    args = parser.parse_args()

    co2 = 650.0
    temp = 24.0
    humidity = 42.0
    lux = 350.0
    started = time.monotonic()
    sent = 0

    with httpx.Client(base_url=args.url, timeout=3.0) as client:
        while args.count == 0 or sent < args.count:
            co2 += random.uniform(5, 25)
            if co2 > 1600 or random.random() < 0.01:
                co2 = random.uniform(550, 700)  # 환기
            temp += random.uniform(-0.05, 0.08)
            humidity += random.uniform(-0.3, 0.3)
            lux += random.uniform(-10, 10)

            payload = {
                "device_id": "mock-esp32",
                "co2_ppm": None if sent < 2 else round(co2),
                "temperature_c": round(temp, 1),
                "humidity_pct": round(min(max(humidity, 0), 100), 1),
                "illuminance_lux": round(max(lux, 0), 1),
                "uptime_ms": int((time.monotonic() - started) * 1000),
            }
            try:
                res = client.post("/api/sensors", json=payload)
                print(f"[mock-esp32] {res.status_code} co2={payload['co2_ppm']} temp={payload['temperature_c']}")
            except httpx.HTTPError as exc:
                # 실제 펌웨어처럼 전송 실패가 측정을 멈추지 않게 한다.
                print(f"[mock-esp32] 전송 실패: {exc}")
            sent += 1
            time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C는 run.py를 거치지 않고 이 프로세스에도 직접 들어온다. traceback 없이 끝낸다.
        print("[mock-esp32] 종료")
