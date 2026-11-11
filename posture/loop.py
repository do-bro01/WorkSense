"""카메라 프레임을 계속 읽으면서 정해진 간격(초당 1~2회)으로만 분석한다. calibration과 본 프로세스가 같이 쓴다."""

import itertools
import time
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np

from posture.camera import BLOCKED_HINT, Camera, CameraUnavailable
from posture.features import AbsoluteFeatures, Landmarks, compute_features
from posture.landmarks import Detector

READ_FAIL_SEC = 5.0  # 이 시간 동안 프레임이 하나도 안 들어오면 카메라를 잃은 것으로 본다
# 가끔 켜기 한 번 (docs/specs/자세분석_프로세스.md 5장)
WARMUP_SEC = 1.0  # 켠 직후 밝기가 맞춰지는 동안의 프레임은 버린다
BURST_COUNT = 5  # 이만큼 분석해 중앙값 하나를 보낸다
BURST_RATE = 5.0  # 한 번 안에서 초당 분석 횟수. 카메라를 짧게 쓰고 놓아주려고 계속 켜기보다 빠르게 본다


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


def burst(cam: Camera, detector: Detector, tag: str) -> list[Analysis]:
    """가끔 켜기 한 번: 막 연 카메라에서 처음 WARMUP_SEC는 버리고, BURST_COUNT장을 분석한다."""
    end = time.monotonic() + WARMUP_SEC
    while time.monotonic() < end:
        if cam.read() is None:
            time.sleep(0.05)
    return list(itertools.islice(analyze(cam, detector, BURST_RATE, tag), BURST_COUNT))
