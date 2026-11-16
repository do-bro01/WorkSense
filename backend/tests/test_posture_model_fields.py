"""자세 샘플의 모델 분류 결과 필드 (데이터형식 v1.3, 설계 2026-11-13 6.1)."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.app.database.db import Database
from backend.app.schemas import PostureSampleIn
from backend.tests.conftest import load_example


def sample(**over) -> dict:
    return load_example("posture_model.json") | over


def test_sample_with_model_fields_ok():
    s = PostureSampleIn(**sample())
    assert s.posture_class.value == "neck_forward"
    assert s.model.value == "face_shoulder"
    assert s.class_probs["neck_forward"] == 0.87


@pytest.mark.parametrize("field", ["posture_class", "class_probs", "model"])
def test_model_fields_rejected_when_not_ok(field):
    body = {"captured_at": "2026-11-15T05:00:00+00:00", "status": "no_person", "camera_mode": "continuous"}
    body[field] = sample()[field]
    with pytest.raises(ValidationError):
        PostureSampleIn(**body)


def test_class_probs_must_sum_to_one():
    probs = sample()["class_probs"]
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(class_probs={**probs, "neck_forward": 0.77}))  # 합 0.9
    PostureSampleIn(**sample(class_probs={**probs, "neck_forward": 0.875}))  # 합 1.005, 반올림 오차 허용


def test_class_probs_unknown_key_rejected():
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(class_probs={"good": 0.5, "head_down": 0.5}))


def test_class_probs_out_of_range_rejected():
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(class_probs={"good": 1.5, "closer": -0.5, "neck_forward": 0, "looking_down": 0}))


def test_unknown_posture_class_rejected():
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(posture_class="head_down"))


def test_slouch_no_longer_a_class():
    """v1.4 (2026-11-16): 상체 숙이기는 목 빼기로 합쳤다."""
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(posture_class="slouch"))
    with pytest.raises(ValidationError):
        PostureSampleIn(**sample(class_probs={"good": 0.5, "slouch": 0.5}))


def test_posture_model_fields_roundtrip_db(tmp_path):
    db = Database(tmp_path / "t.db")
    s = PostureSampleIn(**sample())
    db.insert_posture(s, datetime(2026, 11, 15, 5, 3, tzinfo=timezone.utc))
    [back] = db.postures_since(datetime(2026, 11, 15, tzinfo=timezone.utc))
    assert back.posture_class == s.posture_class
    assert back.class_probs == s.class_probs
    assert back.model == s.model


def test_sample_without_model_fields_still_ok(tmp_path):
    db = Database(tmp_path / "t.db")
    s = PostureSampleIn(**load_example("posture_ok.json"))
    db.insert_posture(s, datetime(2026, 10, 28, 5, 3, tzinfo=timezone.utc))
    [back] = db.postures_since(datetime(2026, 10, 28, tzinfo=timezone.utc))
    assert back.posture_class is None and back.class_probs is None and back.model is None


def test_legacy_slouch_rows_read_as_neck_forward(tmp_path):
    """v1.3 DB에 남은 slouch 기록 때문에 서버가 시작하지 못했다 (2026-11-16). 읽을 때 neck_forward로 합친다."""
    db = Database(tmp_path / "t.db")
    at = datetime(2026, 11, 15, 5, 3, tzinfo=timezone.utc)
    db.insert_posture(PostureSampleIn(**sample()), at)
    old_probs = '{"good": 0.04, "closer": 0.02, "neck_forward": 0.07, "slouch": 0.85, "looking_down": 0.02}'
    db._conn.execute("UPDATE posture_readings SET posture_class = 'slouch', class_probs = ?", (old_probs,))
    db._conn.commit()
    [back] = db.postures_since(datetime(2026, 11, 15, tzinfo=timezone.utc))
    assert back.posture_class.value == "neck_forward"
    assert {k.value: v for k, v in back.class_probs.items()} == pytest.approx(
        {"good": 0.04, "closer": 0.02, "neck_forward": 0.92, "looking_down": 0.02}
    )
