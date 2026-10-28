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


def test_posture_config_loads():
    from backend.app.config import load_posture_rule

    rule, stale_sec = load_posture_rule()
    assert rule.warning_after_sec < rule.bad_after_sec
    assert stale_sec > 0
    assert rule.classify.bad_prob_threshold == 0.5


def test_posture_config_rejects_warning_after_bad(tmp_path):
    from backend.app.config import load_posture_rule

    path = tmp_path / "posture.yaml"
    path.write_text(
        "state: {warning_after_sec: 200, bad_after_sec: 100, recover_sec: 10, max_gap_sec: 90, absent_after_sec: 10, stale_sec: 90}\n"
        "classification: {bad_prob_threshold: 0.5, rule: {face_scale_ratio_max: 1.1, neck_ratio_min: 0.9, head_pitch_delta_deg_max: 12}}\n"
    )
    with pytest.raises(ValueError):
        load_posture_rule(path)


def test_session_config_loads_and_validates(tmp_path):
    from backend.app.config import load_session_rule

    rule = load_session_rule()
    assert rule.break_after_sec < rule.end_after_sec

    path = tmp_path / "session.yaml"
    path.write_text("break_after_sec: 2000\nend_after_sec: 1800\nmax_gap_sec: 90\n")
    with pytest.raises(ValueError):
        load_session_rule(path)


def test_context_config_loads():
    from backend.app.config import load_context_config

    cfg = load_context_config()
    assert cfg.rules[0].action == "take_break_and_ventilate"
    assert len({r.id for r in cfg.rules}) == len(cfg.rules)
    assert cfg.issues.sitting_warning_min == 100


def test_context_config_rejects_unknown_issue_type(tmp_path):
    from backend.app.config import load_context_config

    path = tmp_path / "context.yaml"
    path.write_text(
        "issues: {sitting_caution_min: 50, sitting_warning_min: 100, co2_trend_window_min: 10, co2_trend_ppm_per_min: 3}\n"
        "notify: {global_cooldown_min: 10}\n"
        "rules:\n  - {id: x, action: y, message: z, cooldown_min: 1, require: [{type: noise}]}\n"
    )
    with pytest.raises(ValueError):
        load_context_config(path)
