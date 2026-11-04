"""M1 실험 기록(JSONL) → 자세별 통계 표."""

import pytest

from posture.summarize import relative_to_good, stats, to_markdown


def rec(pose: str, face_scale: float, neck: float, pitch: float | None = 0.0) -> dict:
    return {
        "pose": pose,
        "status": "ok",
        "features": {
            "face_scale": face_scale,
            "neck": neck,
            "head_pitch_deg": pitch,
            "shoulder_height": 0.7,
            "shoulder_tilt_deg": 0.0,
            "head_top": 0.3,
        },
    }


RECORDS = [
    rec("good", 0.50, 0.80),
    rec("good", 0.52, 0.76),
    rec("closer", 0.60, 0.78, pitch=None),
    rec("closer", 0.62, 0.78),
    {"pose": "closer", "status": "no_person", "features": None},
]


def test_stats_per_pose_and_feature():
    s = stats(RECORDS)
    assert s["good"]["n"] == 2 and s["good"]["usable"] == 2
    assert s["closer"]["n"] == 3 and s["closer"]["usable"] == 2
    face = s["good"]["features"]["face_scale"]
    assert face["mean"] == pytest.approx(0.51)
    assert face["min"] == pytest.approx(0.50) and face["max"] == pytest.approx(0.52)


def test_missing_values_are_skipped_not_zero():
    # closer의 pitch는 하나가 None이라 남은 하나(0.0)만으로 평균을 낸다
    assert stats(RECORDS)["closer"]["features"]["head_pitch_deg"]["mean"] == pytest.approx(0.0)


def test_relative_uses_ratio_for_scales_and_difference_for_angles():
    rel = relative_to_good(stats(RECORDS))
    assert rel["closer"]["face_scale_ratio"] == pytest.approx(0.61 / 0.51)
    assert rel["closer"]["neck_ratio"] == pytest.approx(0.78 / 0.78)
    assert rel["closer"]["head_pitch_delta_deg"] == pytest.approx(0.0)
    assert rel["good"]["face_scale_ratio"] == pytest.approx(1.0)


def test_relative_needs_good_pose():
    with pytest.raises(ValueError):
        relative_to_good(stats([rec("closer", 0.6, 0.78)]))


def test_markdown_has_a_row_per_pose():
    md = to_markdown(stats(RECORDS))
    assert "| good" in md and "| closer" in md
