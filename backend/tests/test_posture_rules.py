"""자세 샘플의 필드 조합 규칙 (docs/데이터형식.md 2번)."""

import pytest
from pydantic import ValidationError

from backend.app.schemas import PostureSampleIn

FEATURES = {
    "face_scale_ratio": 1.1,
    "head_top_ratio": 1.2,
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


def test_head_top_ratio_is_required():
    no_head_top = {k: v for k, v in FEATURES.items() if k != "head_top_ratio"}
    with pytest.raises(ValidationError):
        PostureSampleIn.model_validate(sample(status="ok", features=no_head_top))


def test_shoulder_based_features_are_optional():
    # 어깨가 화면에 안 보이면 neck_ratio와 어깨 값은 빼고 보낸다
    PostureSampleIn.model_validate(sample(status="ok", features=FEATURES))
    PostureSampleIn.model_validate(sample(status="ok", features=FEATURES | {"neck_ratio": 0.85, "shoulder_height_ratio": 1.02}))

