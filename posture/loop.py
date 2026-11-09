"""카메라 프레임을 계속 읽으면서 정해진 간격(초당 1~2회)으로만 분석한다. calibration과 본 프로세스가 같이 쓴다."""

import time
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from posture.camera import BLOCKED_HINT, Camera, CameraUnavailable
from posture.features import AbsoluteFeatures, Landmarks, compute_features
from posture.landmarks import Detector

READ_FAIL_SEC = 5.0  # 이 시간 동안 프레임이 하나도 안 들어오면 카메라를 잃은 것으로 본다


@dataclass
class Analysis:
    frame: np.ndarray  # 미리보기에만 쓰고 저장하지 않는다
    landmarks: Landmarks | None
    features: AbsoluteFeatures | None  # 얼굴을 못 찾으면 None
    ms: float


def analyze(cam: Camera, detector: Detector, rate: float, tag: str) -> Iterator[Analysis]:
    period = 1.0 / rate
    last = 0.0
    miss_since: float | None = None
    warned_blocked = False
    while True:
        frame = cam.read()  # 분석하지 않는 프레임도 읽어서 버려야 오래된 프레임이 쌓이지 않는다
        now = time.monotonic()
        if frame is None:
            miss_since = miss_since or now
            if now - miss_since > READ_FAIL_SEC:
                raise CameraUnavailable(f"카메라에서 {READ_FAIL_SEC:.0f}초 동안 화면이 들어오지 않았습니다.")
            time.sleep(0.05)
            continue
        miss_since = None
        if now - last < period:
            continue
        last = now

        if not warned_blocked and cam.looks_blocked(frame):
            print(f"[{tag}] {BLOCKED_HINT}")
            warned_blocked = True

        t0 = time.perf_counter()
        lm = detector.detect(frame)
        features = compute_features(lm) if lm is not None else None
        yield Analysis(frame, lm, features, (time.perf_counter() - t0) * 1000)
