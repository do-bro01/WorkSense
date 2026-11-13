"""학습 파이프라인 시험용 합성 데이터셋. 실제 촬영 데이터 형식(posture/dataset.py)과 똑같이 쓴다.

참가자마다 얼굴 크기·앉은 높이·카메라 각도가 조금씩 다르고, 자세마다 머리 높이·얼굴 크기·고개 각도·어깨가 다르다.
구도 head_only는 어깨가 화면 밖이라 어깨 visibility가 낮다.
"""

import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from posture.dataset import FRAMINGS, SEGMENT_POSES, SegmentWriter, frame_record
from posture.features import Landmarks, Point, compute_features
from posture.model_input import FACE_OVAL

W, H = 640, 480
# 머리 내려감, 얼굴 크기 배율, 고개 각도(도), 어깨 내려감
SHAPES = {
    "baseline": (0.0, 1.0, 0.0, 0.0),
    "good": (0.0, 1.0, 0.0, 0.0),
    "closer": (-0.05, 1.18, 6.0, 0.0),
    "neck_forward": (0.09, 1.04, 6.0, 0.01),
    "slouch": (0.15, 1.2, 16.0, 0.06),
    "looking_down": (0.07, 1.02, 26.0, 0.0),
}


def synth_landmarks(rng: random.Random, person: dict, framing: str, pose: str) -> Landmarks:
    drop, scale, pitch, sh_drop = SHAPES[pose]
    noise = lambda s: rng.gauss(0, s)  # noqa: E731
    drop += noise(0.006)
    scale *= 1 + noise(0.015)
    pitch += noise(2.0)
    cx = 0.5 + person["dx"] + noise(0.01)
    top = person["top"] + drop
    rx = person["half_w"] * scale
    ry = rx * 1.3
    cy = top + ry
    squash = math.cos(math.radians(pitch + person["tilt"]))
    face = [None] * 478
    for k, idx in enumerate(FACE_OVAL):
        a = -math.pi / 2 + 2 * math.pi * k / len(FACE_OVAL)
        face[idx] = (cx + rx * math.cos(a), cy + ry * math.sin(a) * (squash if math.sin(a) > 0 else 1), 0.0)
    for i in range(478):
        if face[i] is None:
            jr = random.Random(i)
            jx, jy = jr.uniform(-0.8, 0.8), jr.uniform(-0.85, 0.9)
            face[i] = (cx + rx * jx * 0.75, cy + ry * jy * 0.8 * squash + ry * 0.2 * (1 - squash), 0.03 * jy * math.sin(math.radians(pitch)))
    shoulder_y = person["shoulder"] + sh_drop + noise(0.004)
    vis = 0.95 if framing == "shoulders" else 0.15
    pose_pts = [(0.5, 0.5, 0.0, 0.0)] * 33
    pose_pts[0] = (cx, cy, 0.0, 0.9)
    pose_pts[11] = (0.5 + 0.24, shoulder_y + noise(0.003), 0.0, vis)
    pose_pts[12] = (0.5 - 0.24, shoulder_y + noise(0.003), 0.0, vis)
    r = math.radians(pitch)
    px = lambda p, v=1.0: Point(p[0] * W, p[1] * H, v)  # noqa: E731
    return Landmarks(
        face_left=px(face[234]),
        face_right=px(face[454]),
        forehead=px(face[10]),
        rotation=[[1, 0, 0], [0, math.cos(r), -math.sin(r)], [0, math.sin(r), math.cos(r)]],
        nose=px(pose_pts[0], 0.9),
        shoulder_a=px(pose_pts[11], vis),
        shoulder_b=px(pose_pts[12], vis),
        image_width=W,
        image_height=H,
        face_mesh=tuple(face),
        pose_points=tuple(pose_pts),
    )


def make_dataset(root: Path, participants: int, frames_per_segment: int, seed: int = 0) -> None:
    rng = random.Random(seed)
    t = datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc)
    for p in range(1, participants + 1):
        person = {
            "dx": rng.uniform(-0.05, 0.05),
            "top": rng.uniform(0.15, 0.25),
            "half_w": rng.uniform(0.09, 0.13),
            "tilt": rng.uniform(-5, 5),
            "shoulder": rng.uniform(0.85, 0.92),
        }
        for framing in FRAMINGS:
            for pose in SEGMENT_POSES:
                w = SegmentWriter(root, f"P{p}", framing, pose, t)
                for i in range(frames_per_segment):
                    lm = synth_landmarks(rng, person, framing, pose)
                    w.add(frame_record(t + timedelta(milliseconds=125 * i), lm, compute_features(lm)))
                w.finish()
                t += timedelta(minutes=2)
