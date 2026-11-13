"""가짜 자세 분석 프로세스. 웹캠 대신 docs/데이터형식.md 2번 형식으로 분석 결과를 보낸다.

    uv run python scripts/mock_posture.py --interval 1
    uv run python scripts/mock_posture.py --live      # 라이브 뷰(127.0.0.1:8001)도 흉내 낸다 (scripts/mock_live.py)

바른 자세 구간과 나쁜 자세 구간을 번갈아 보내고, 가끔 자리를 비운 것처럼 no_person을 보낸다.
대시보드에서 회의 모드·일시정지를 켜거나 화면이 잠기면 (GET /api/control) 실제 자세 분석 프로세스처럼 paused를 보낸다.
"""

import argparse
import os
import random
import time
from datetime import datetime, timezone

import httpx

DEFAULT_URL = os.environ.get("WORKSENSE_API_URL", "http://127.0.0.1:8000")


# 어깨가 화면 아래로 잘려 어깨 값을 못 재는 비율 (맥북 내장 카메라에서 흔하다)
SHOULDER_HIDDEN_RATE = 0.3


def sample(bad: bool) -> dict:
    # 값의 크기는 M1 실험(docs/specs/자세분석_프로세스.md "M1 결과")의 목 빼기·고개 숙이기 근처로 잡았다
    if bad:
        face, top, pitch, neck = random.gauss(1.05, 0.03), random.gauss(1.30, 0.04), random.gauss(14, 3), random.gauss(0.80, 0.04)
        prob = random.uniform(0.65, 0.95)
    else:
        face, top, pitch, neck = random.gauss(1.0, 0.02), random.gauss(1.0, 0.02), random.gauss(2, 1.5), random.gauss(1.0, 0.02)
        prob = random.uniform(0.02, 0.3)
    features = {
        "face_scale_ratio": round(face, 3),
        # 화면 y는 위가 0이라 머리가 내려가면 비율이 커진다
        "head_top_ratio": round(top, 3),
        "head_pitch_delta_deg": round(pitch, 1),
    }
    if random.random() >= SHOULDER_HIDDEN_RATE:
        features |= {
            "neck_ratio": round(neck, 3),
            "shoulder_height_ratio": round(random.gauss(1.03 if bad else 1.0, 0.01), 3),
            "shoulder_tilt_delta_deg": round(random.gauss(0, 1.5), 1),
        }
    # 학습한 자세 모델의 결과처럼 (데이터형식 v1.3). 나쁜 자세 구간은 목 빼기
    cls = "neck_forward" if prob >= 0.5 else "good"
    probs = {"good": 0.02, "closer": 0.02, "neck_forward": 0.02, "slouch": 0.02, "looking_down": 0.02}
    probs[cls] = 0.92
    return {
        "features": features,
        "bad_prob": round(prob, 2),
        "label": "bad" if prob >= 0.5 else "good",
        "posture_class": cls,
        "class_probs": probs,
        "model": "face_shoulder" if "neck_ratio" in features else "face",
    }


CONTROL_CHECK_SEC = 3.0


def read_control(client: httpx.Client) -> dict | None:
    """서버의 일시정지 상태. 읽지 못하면 None (그동안은 평소처럼 보낸다)."""
    try:
        res = client.get("/api/control")
        return res.json() if res.status_code == 200 else None
    except httpx.HTTPError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="가짜 자세 분석")
    parser.add_argument("--url", default=DEFAULT_URL, help="서버 주소")
    parser.add_argument("--interval", type=float, default=1.0, help="전송 간격(초)")
    # 기본 240초: 나쁜 자세 구간이 WARNING(30초)과 BAD(180초)까지 가도록 (backend/config/posture.yaml)
    parser.add_argument("--phase", type=float, default=240.0, help="바른/나쁜 자세 구간 길이(초)")
    parser.add_argument("--mode", choices=["continuous", "interval"], default="continuous")
    parser.add_argument("--count", type=int, default=0, help="보낼 횟수 (0이면 계속)")
    parser.add_argument("--live", action="store_true", help="대시보드 '자세 보기'용 가짜 라이브 뷰 서버도 띄움")
    parser.add_argument("--live-port", type=int, default=8001)
    args = parser.parse_args()
    if args.live:
        from mock_live import run_live

        run_live(args.live_port)

    started = time.monotonic()
    sent = 0
    control, checked = None, 0.0
    with httpx.Client(base_url=args.url, timeout=3.0) as client:
        while args.count == 0 or sent < args.count:
            if time.monotonic() - checked >= CONTROL_CHECK_SEC:
                control, checked = read_control(client), time.monotonic()
            bad = int((time.monotonic() - started) // args.phase) % 2 == 1
            payload = {
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "camera_mode": args.mode,
            }
            if control and control.get("paused"):
                payload["status"] = "paused"
                payload["pause_reason"] = control["pause_reason"]
            elif control and control.get("screen_locked"):
                payload["status"] = "paused"
                payload["pause_reason"] = "screen_locked"
            elif random.random() < 0.03:
                payload["status"] = "no_person"
            else:
                payload["status"] = "ok"
                payload |= sample(bad)
            try:
                res = client.post("/api/posture", json=payload)
                print(f"[mock-posture] {res.status_code} {payload['status']} {payload.get('label', '-')}")
            except httpx.HTTPError as exc:
                print(f"[mock-posture] 전송 실패: {exc}")
            sent += 1
            time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        # Ctrl+C는 run.py를 거치지 않고 이 프로세스에도 직접 들어온다. traceback 없이 끝낸다.
        print("[mock-posture] 종료")
