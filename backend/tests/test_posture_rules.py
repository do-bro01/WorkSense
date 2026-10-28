"""자세 샘플의 필드 조합 규칙 (docs/데이터형식.md 2번)."""

import pytest
from pydantic import ValidationError

from backend.app.schemas import PostureSampleIn

FEATURES = {
    "face_scale_ratio": 1.1,
    "neck_ratio": 0.9,
    "head_pitch_delta_deg": 10.0,
}


def sample(**kw) -> dict:
    base = {"captured_at": "2026-10-28T14:00:00+09:00", "camera_mode": "continuous"}
    return base | kw


def test_ok_requires_features():
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status="ok"))


def test_ok_with_features_is_accepted_even_before_classifier_exists():
    # 분류기를 학습하기 전에는 bad_prob, label 없이 특징값만 보낼 수 있다.
    PostureSampleIn.model_validate(sample(status="ok", features=FEATURES))


@pytest.mark.parametrize("status", ["no_person", "paused", "camera_unavailable"])
def test_non_ok_must_not_carry_features(status):
    extra = {"pause_reason": "user"} if status == "paused" else {}
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status=status, features=FEATURES, **extra))


def test_non_ok_must_not_carry_classification():
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status="no_person", bad_prob=0.8, label="bad"))


def test_paused_requires_reason():
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status="paused"))
    PostureSampleIn.model_validate(sample(status="paused", pause_reason="screen_locked"))


def test_reason_only_allowed_when_paused():
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status="no_person", pause_reason="meeting"))


def test_naive_datetime_is_rejected():
    payload = sample(status="no_person") | {"captured_at": "2026-10-28T14:00:00"}
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(payload)


def test_shoulder_tilt_is_optional():
    PostureSampleIn.model_validate(
        sample(status="ok", features=FEATURES | {"shoulder_tilt_delta_deg": -2.5})
    )
