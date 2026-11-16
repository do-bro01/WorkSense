"""가짜 라이브 뷰 (설계 4.2). 웹캠 없이 대시보드 "자세 보기"·"데이터 수집" 화면을 확인할 때 쓴다.

    uv run python scripts/mock_posture.py --live      # 서버 샘플 + 라이브 뷰(127.0.0.1:8001)

합성 얼굴 점이 바른 자세 → 목 빼기 → 바른 자세 → 아래 보기 → 상체 숙이기를 천천히 오간다.
실제 자세 분석 프로세스와 같은 LiveHub·LiveServer를 쓰므로 수집 API(record/start·stop)도 그대로 동작한다.
수집 파일은 data/mock_dataset/에 쓴다 (실제 데이터와 섞이지 않게).
"""

import math
import random
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from posture.features import AbsoluteFeatures, Landmarks, Point, to_relative  # noqa: E402
from posture.live import LiveHub, LiveServer, frame_payload  # noqa: E402
from posture.poses import CLASSES  # noqa: E402

FACE_OVAL = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
    152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)  # fmt: skip
W, H = 640, 480
RATE = 8.0
# (자세, 초) 순환. 목 빼기·아래 보기·상체 숙이기는 머리가 화면에서 내려간다
CYCLE = (("good", 6), ("neck_forward", 6), ("good", 4), ("looking_down", 6), ("slouch", 5))
POSE_SHAPE = {  # 머리 내려감(정규화 y), 얼굴 크기 배율, 고개 각도(도), 어깨 내려감
    "good": (0.0, 1.0, 0.0, 0.0),
    "closer": (-0.05, 1.15, 5.0, 0.0),
    "neck_forward": (0.09, 1.03, 8.0, 0.0),
    "looking_down": (0.08, 1.02, 24.0, 0.0),
    "slouch": (0.16, 1.2, 18.0, 0.05),
}
BASE_TOP = 0.2  # 바른 자세 이마 끝 y
BASE_HALF_W = 0.11  # 바른 자세 얼굴 반폭 (정규화 x)
_JITTER = [(random.Random(i).uniform(-0.8, 0.8), random.Random(i + 999).uniform(-0.85, 0.9)) for i in range(478)]


def pose_at(t: float) -> tuple[str, float]:
    """t초 시점의 자세와, 다음 자세로 넘어가는 정도(0~1)."""
    total = sum(s for _, s in CYCLE)
    t %= total
    for name, secs in CYCLE:
        if t < secs:
            return name, min(t / 1.5, 1.0)  # 1.5초에 걸쳐 자세를 바꾼다
        t -= secs
    return "good", 1.0


def shape(t: float) -> tuple[str, tuple[float, float, float, float]]:
    name, k = pose_at(t)
    total = sum(s for _, s in CYCLE)
    prev = CYCLE[[n for n, _ in CYCLE].index(name) - 1][0] if k < 1 else name
    if name == "good" and t % total < CYCLE[0][1]:
        prev = CYCLE[-1][0] if k < 1 else name
    a, b = POSE_SHAPE[prev], POSE_SHAPE[name]
    return name, tuple(x + (y - x) * k for x, y in zip(a, b))


def landmarks(t: float, fixed: tuple[float, float, float, float] | None = None) -> Landmarks:
    drop, scale, pitch, sh_drop = fixed if fixed is not None else shape(t)[1]
    sway = 0.006 * math.sin(t * 1.3)
    cx, top = 0.5 + sway, BASE_TOP + drop
    rx, ry = BASE_HALF_W * scale, BASE_HALF_W * scale * 1.3
    cy = top + ry
    squash = math.cos(math.radians(pitch))  # 고개를 숙이면 얼굴이 세로로 짧아 보인다
    face = [None] * 478
    for k, idx in enumerate(FACE_OVAL):
        a = -math.pi / 2 + 2 * math.pi * k / len(FACE_OVAL)
        face[idx] = (cx + rx * math.cos(a), cy + ry * math.sin(a) * (squash if math.sin(a) > 0 else 1), 0.0)
    for i in range(478):
        if face[i] is None:
            jx, jy = _JITTER[i]
            face[i] = (cx + rx * jx * 0.75, cy + ry * jy * 0.8 * squash + ry * 0.15 * (1 - squash), 0.02 * jy)
    shoulder_y = 0.9 + sh_drop
    vis = 0.95 if shoulder_y < 0.97 else 0.2
    pose = [(0.5, 0.5, 0.0, 0.0)] * 33
    pose[11] = (0.5 + 0.24, shoulder_y, 0.0, vis)
    pose[12] = (0.5 - 0.24, shoulder_y, 0.0, vis)
    pose[0] = (cx, cy, 0.0, 0.9)
    pose[7] = (cx + rx * 1.02, cy + ry * 0.05, 0.0, 0.9)  # 귀 (MediaPipe 왼쪽 = 화면 오른쪽)
    pose[8] = (cx - rx * 1.02, cy + ry * 0.05, 0.0, 0.9)
    pose[13] = (0.5 + 0.3, shoulder_y + 0.2, 0.0, 0.1)  # 팔꿈치는 화면 밖 (노트북 카메라에서 흔함)
    pose[14] = (0.5 - 0.3, shoulder_y + 0.2, 0.0, 0.1)
    px = lambda p, v=1.0: Point(p[0] * W, p[1] * H, v)  # noqa: E731
    r = math.radians(pitch)
    return Landmarks(
        face_left=px(face[234]),
        face_right=px(face[454]),
        forehead=px(face[10]),
        rotation=[[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]],
        nose=px(pose[0], 0.9),
        shoulder_a=px(pose[11], vis),
        shoulder_b=px(pose[12], vis),
        image_width=W,
        image_height=H,
        face_mesh=tuple(face),
        pose_points=tuple(pose),
    )


def features_of(lm: Landmarks) -> AbsoluteFeatures:
    from posture.features import compute_features

    return compute_features(lm)


def probs_for(name: str) -> dict[str, float]:
    raw = {c: random.uniform(0.01, 0.06) for c in CLASSES}
    raw[name] = random.uniform(0.7, 0.9)
    total = sum(raw.values())
    return {c: round(v / total, 4) for c, v in raw.items()}


def run_live(port: int = 8001, dataset_root: Path = ROOT / "data" / "mock_dataset") -> None:
    hub = LiveHub(dataset_root=dataset_root)
    server = LiveServer(hub, port)
    port = server.start()
    print(f"[mock-live] 라이브 뷰 서버: http://127.0.0.1:{port}")
    baseline = features_of(landmarks(0.0, POSE_SHAPE["good"]))
    hub.set_hello({"connections": {"face_oval": [[a, b] for a, b in zip(FACE_OVAL, FACE_OVAL[1:] + FACE_OVAL[:1])], "shoulders": [[11, 12]]}, "baseline": baseline.as_baseline()})
    hub.set_status(camera="open", calibration_id=1, model="face_shoulder")
    started = time.monotonic()
    cal_started: float | None = None

    def loop() -> None:
        nonlocal cal_started
        while True:
            t = time.monotonic() - started
            lm = landmarks(t)
            f = features_of(lm)
            name, _ = shape(t)
            model_name = "face_shoulder" if lm.shoulder_a.visibility >= 0.5 else "face"
            now = datetime.now(timezone.utc)
            hub.publish(frame_payload(now, "ok", lm, to_relative(f, baseline), baseline, model={"name": model_name, "probs": probs_for(name)}))
            hub.record_add(now, lm, f)
            if cal_started is None and hub.take_calibration_request():
                cal_started = time.monotonic()
            if cal_started is not None:
                el = time.monotonic() - cal_started
                if el < 2:
                    hub.publish_event("calibration", {"phase": "countdown", "left": round(2 - el, 1), "frames": 0, "total": 0})
                elif el < 6:
                    n = int((el - 2) * RATE)
                    hub.publish_event("calibration", {"phase": "recording", "left": round(6 - el, 1), "frames": n, "total": n})
                else:
                    hub.publish_event("calibration", {"phase": "done", "left": 0, "frames": 32, "total": 32, "calibration_id": 1})
                    hub.finish_calibration()
                    cal_started = None
            time.sleep(1 / RATE)

    threading.Thread(target=loop, name="mock-live", daemon=True).start()
