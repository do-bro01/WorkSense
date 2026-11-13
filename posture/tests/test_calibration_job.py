"""웹에서 하는 바른 자세 기준값 등록 진행 (설계 4.2 POST /calibrate). 시간은 monotonic 초."""

import pytest

from posture.calibration_job import CalibrationJob
from posture.features import AbsoluteFeatures, compute_features
from posture.tests.test_features import upright

F = compute_features(upright())


def test_job_phases():
    job = CalibrationJob(started=100.0, countdown=5.0, seconds=30.0)
    p = job.feed(101.0, F)
    assert p["phase"] == "countdown" and p["left"] == pytest.approx(4.0) and p["frames"] == 0
    p = job.feed(106.0, F)
    assert p["phase"] == "recording" and p["left"] == pytest.approx(29.0) and p["frames"] == 1
    p = job.feed(135.5, F)
    assert p["phase"] == "done"
    assert job.finished


def test_countdown_frames_not_used():
    job = CalibrationJob(started=0.0, countdown=5.0, seconds=30.0)
    odd = AbsoluteFeatures(face_scale=9.0, head_top=9.0, head_pitch_deg=90.0)
    for t in range(5):
        job.feed(float(t), odd)
    for t in range(5, 35):
        job.feed(float(t), F)
    job.feed(35.0, F)
    assert job.result().face_scale == pytest.approx(F.face_scale)


def test_job_fails_when_face_rare():
    job = CalibrationJob(started=0.0, countdown=0.0, seconds=10.0)
    for t in range(10):
        job.feed(float(t), F if t < 3 else None)
    p = job.feed(10.0, None)
    assert p["phase"] == "failed"
    assert job.result() is None


def test_job_baseline_is_median():
    job = CalibrationJob(started=0.0, countdown=0.0, seconds=3.0)
    for t, top in enumerate([0.30, 0.31, 0.90]):
        job.feed(float(t), AbsoluteFeatures(face_scale=0.1, head_top=top, head_pitch_deg=0.0))
    job.feed(3.0, None)
    assert job.result().head_top == pytest.approx(0.31)


def test_done_phase_reported_once_then_stays():
    job = CalibrationJob(started=0.0, countdown=0.0, seconds=1.0)
    job.feed(0.5, F)
    assert job.feed(1.0, F)["phase"] == "done"
    assert job.feed(2.0, None)["phase"] == "done"
    assert job.feed(2.0, None)["frames"] == 1
