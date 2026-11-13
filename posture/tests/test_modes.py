"""카메라 모드·일시정지 판단 (docs/specs/자세분석_프로세스.md 5장). 카메라 없이 확인한다."""

from datetime import datetime, timezone

import pytest

from backend.app.schemas import PostureSampleIn
from posture.features import AbsoluteFeatures
from posture.modes import combine_burst, default_mode, pause_reason
from posture.sample import make_sample

AT = datetime(2026, 11, 11, 8, 0, tzinfo=timezone.utc)


def face(head_top: float, shoulders: bool = True) -> AbsoluteFeatures:
    if shoulders:
        return AbsoluteFeatures(face_scale=0.2, head_top=head_top, head_pitch_deg=5.0, neck=0.45, shoulder_height=0.8, shoulder_tilt_deg=1.0)
    return AbsoluteFeatures(face_scale=0.2, head_top=head_top, head_pitch_deg=5.0)


def test_default_mode():
    assert default_mode("win32") == "interval"
    assert default_mode("darwin") == "continuous"
    assert default_mode("linux") == "continuous"


def test_pause_reason():
    assert pause_reason(None) is None  # 서버를 못 읽으면 평소처럼 분석한다
    assert pause_reason({"paused": False, "screen_locked": False}) is None
    assert pause_reason({"paused": True, "pause_reason": "meeting", "screen_locked": False}) == "meeting"
    assert pause_reason({"paused": False, "screen_locked": True}) == "screen_locked"


def test_pause_reason_paused_wins_over_screen_lock():
    assert pause_reason({"paused": True, "pause_reason": "user", "screen_locked": True}) == "user"


def test_pause_reason_missing_reason_is_user():
    assert pause_reason({"paused": True, "pause_reason": None}) == "user"


def test_combine_burst_median():
    combined = combine_burst([face(1.0), face(9.0), face(2.0)])
    assert combined is not None and combined.head_top == 2.0


def test_combine_burst_too_few_faces_is_none():
    assert combine_burst([face(1.0), face(1.0), None, None, None]) is None
    assert combine_burst([]) is None


def test_combine_burst_half_faces_is_enough():
    combined = combine_burst([face(1.0), face(3.0), None, None])
    assert combined is not None and combined.head_top == 2.0


def test_combine_burst_partial_shoulders_keeps_face_only():
    items = [face(1.0), face(1.0), face(1.0, shoulders=False), face(1.0, shoulders=False), face(1.0, shoulders=False)]
    combined = combine_burst(items)
    assert combined is not None
    assert combined.head_top == 1.0 and combined.neck is None and combined.shoulder_height is None


@pytest.mark.parametrize("mode", ["continuous", "interval"])
@pytest.mark.parametrize("reason", ["meeting", "user", "screen_locked"])
def test_paused_sample_valid(mode, reason):
    parsed = PostureSampleIn.model_validate(make_sample(AT, mode, status="paused", pause_reason=reason))
    assert parsed.pause_reason.value == reason and parsed.camera_mode.value == mode
