"""docs/examples/의 예시 JSON이 backend/app/schemas.py 모델과 맞는지 검증한다."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.app.schemas import (
    CalibrationIn,
    ContextOut,
    ControlIn,
    PostureSampleIn,
    SensorReadingIn,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "examples"

CASES = [
    ("sensors.json", SensorReadingIn),
    ("sensors_warming_up.json", SensorReadingIn),
    ("posture_ok.json", PostureSampleIn),
    ("posture_model.json", PostureSampleIn),
    ("posture_no_person.json", PostureSampleIn),
    ("posture_paused.json", PostureSampleIn),
    ("calibration.json", CalibrationIn),
    ("context.json", ContextOut),
    ("control.json", ControlIn),
]


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(("name", "model"), CASES)
def test_example_matches_model(name, model):
    model.model_validate(load(name))


def test_every_example_is_checked():
    on_disk = {p.name for p in EXAMPLES.glob("*.json")}
    assert on_disk == {name for name, _ in CASES}


def test_unknown_key_is_rejected():
    payload = load("sensors.json") | {"co2": 800}
    with pytest.raises(ValidationError):
        SensorReadingIn.model_validate(payload)


def test_out_of_range_value_is_rejected():
    payload = load("sensors.json") | {"humidity_pct": 120}
    with pytest.raises(ValidationError):
        SensorReadingIn.model_validate(payload)
