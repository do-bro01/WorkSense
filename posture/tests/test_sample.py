"""서버로 보내는 샘플 만들기 (데이터형식.md 2번). 만든 샘플은 서버 모델로 바로 검증한다."""

from datetime import datetime, timezone

import pytest

from backend.app.schemas import PostureSampleIn
from posture.features import AbsoluteFeatures
from posture.sample import Analyzer, make_sample

AT = datetime(2026, 11, 4, 8, 0, tzinfo=timezone.utc)
BASE = AbsoluteFeatures(face_scale=0.1, head_top=0.3, head_pitch_deg=-2.0, neck=0.75, shoulder_height=0.7, shoulder_tilt_deg=0.0)


def test_ok_sample_has_features_and_calibration_id():
    s = make_sample(AT, "continuous", features={"face_scale_ratio": 1.0, "head_top_ratio": 1.0, "head_pitch_delta_deg": 0.0}, calibration_id=3)
    parsed = PostureSampleIn.model_validate(s)
    assert parsed.status.value == "ok" and parsed.calibration_id == 3
    assert "bad_prob" not in s and "label" not in s  # 분류기 전에는 빼고 보낸다


@pytest.mark.parametrize("status", ["no_person", "camera_unavailable"])
def test_non_ok_samples_carry_no_features(status):
    s = make_sample(AT, "continuous", status=status)
    assert PostureSampleIn.model_validate(s).features is None


def test_paused_sample_needs_reason():
    PostureSampleIn.model_validate(make_sample(AT, "continuous", status="paused", pause_reason="meeting"))
    with pytest.raises(ValueError):
        make_sample(AT, "continuous", status="paused")


def test_captured_at_has_timezone():
    assert make_sample(AT, "continuous", status="no_person")["captured_at"].endswith("+00:00")


def test_analyzer_turns_frame_result_into_sample():
    a = Analyzer(calibration_id=7, baseline=BASE, camera_mode="continuous")
    s = a.sample(AbsoluteFeatures(face_scale=0.1, head_top=0.39, head_pitch_deg=12.0), AT)
    parsed = PostureSampleIn.model_validate(s)
    assert parsed.calibration_id == 7
    assert parsed.features.head_top_ratio == pytest.approx(1.3)
    assert parsed.features.head_pitch_delta_deg == pytest.approx(14.0)
    assert parsed.features.neck_ratio is None  # 지금 어깨가 안 보였다


def test_analyzer_sends_no_person_when_face_not_found():
    a = Analyzer(calibration_id=7, baseline=BASE, camera_mode="continuous")
    assert PostureSampleIn.model_validate(a.sample(None, AT)).status.value == "no_person"
