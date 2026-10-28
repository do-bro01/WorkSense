import pytest

from backend.app.config import METRICS, load_environment_rules


def test_default_config_loads_every_metric():
    rules = load_environment_rules()
    assert set(rules) == set(METRICS)
    assert [b.name for b in rules["co2_ppm"].bands] == ["normal", "caution", "ventilate"]
    assert rules["co2_ppm"].bands[1].lower == 1000


def test_state_names_match_schema_enums():
    # 설정 파일의 상태 이름이 API 응답 형식(EnvironmentView)의 값과 같아야 한다.
    from backend.app.schemas import Co2State, LevelState, LightState

    rules = load_environment_rules()
    expected = {
        "co2_ppm": {s.value for s in Co2State},
        "temperature_c": {s.value for s in LevelState},
        "humidity_pct": {s.value for s in LevelState},
        "illuminance_lux": {s.value for s in LightState},
    }
    for metric, names in expected.items():
        assert {b.name for b in rules[metric].bands} == names


def test_missing_metric_is_an_error(tmp_path):
    path = tmp_path / "env.yaml"
    path.write_text("co2_ppm:\n  bands: [[normal, null]]\n  hysteresis: 0\n  sustain_sec: 0\n  ema_tau_sec: 0\n")
    with pytest.raises(ValueError):
        load_environment_rules(path)
