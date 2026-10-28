"""설정 파일과 경로."""

import os
from pathlib import Path

import yaml

from backend.app.analysis.environment import Band, MetricRule
from backend.app.analysis.posture import ClassifyRule, PostureRule
from backend.app.analysis.session import SessionRule

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "data" / "worksense.db"
DEFAULT_ENVIRONMENT_CONFIG = ROOT / "backend" / "config" / "environment.yaml"
DEFAULT_POSTURE_CONFIG = ROOT / "backend" / "config" / "posture.yaml"
DEFAULT_SESSION_CONFIG = ROOT / "backend" / "config" / "session.yaml"

# 센서 지표 이름. SensorReadingIn의 필드 이름과 같다.
METRICS = ("co2_ppm", "temperature_c", "humidity_pct", "illuminance_lux")


def db_path_from_env() -> Path:
    return Path(os.environ.get("WORKSENSE_DB_PATH", DEFAULT_DB_PATH))


def load_environment_rules(path: Path = DEFAULT_ENVIRONMENT_CONFIG) -> dict[str, MetricRule]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    missing = set(METRICS) - set(raw)
    if missing:
        raise ValueError(f"{path}에 판정 기준이 없는 지표: {sorted(missing)}")
    rules = {}
    for metric in METRICS:
        item = raw[metric]
        rules[metric] = MetricRule(
            bands=[Band(name, lower) for name, lower in item["bands"]],
            hysteresis=float(item["hysteresis"]),
            sustain_sec=float(item["sustain_sec"]),
            ema_tau_sec=float(item["ema_tau_sec"]),
        )
    return rules


def load_posture_rule(path: Path = DEFAULT_POSTURE_CONFIG) -> tuple[PostureRule, float]:
    """자세 판정 기준과 stale_sec(마지막 샘플이 오래됐다고 보는 시간)를 읽는다."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    state, cls = raw["state"], raw["classification"]
    rule = PostureRule(
        warning_after_sec=float(state["warning_after_sec"]),
        bad_after_sec=float(state["bad_after_sec"]),
        recover_sec=float(state["recover_sec"]),
        max_gap_sec=float(state["max_gap_sec"]),
        absent_after_sec=float(state["absent_after_sec"]),
        classify=ClassifyRule(
            bad_prob_threshold=float(cls["bad_prob_threshold"]),
            face_scale_ratio_max=float(cls["rule"]["face_scale_ratio_max"]),
            neck_ratio_min=float(cls["rule"]["neck_ratio_min"]),
            head_pitch_delta_deg_max=float(cls["rule"]["head_pitch_delta_deg_max"]),
        ),
    )
    if rule.warning_after_sec >= rule.bad_after_sec:
        raise ValueError("warning_after_sec는 bad_after_sec보다 작아야 한다")
    return rule, float(state["stale_sec"])


def load_session_rule(path: Path = DEFAULT_SESSION_CONFIG) -> SessionRule:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    rule = SessionRule(
        break_after_sec=float(raw["break_after_sec"]),
        end_after_sec=float(raw["end_after_sec"]),
        max_gap_sec=float(raw["max_gap_sec"]),
    )
    if rule.break_after_sec >= rule.end_after_sec:
        raise ValueError("break_after_sec는 end_after_sec보다 작아야 한다")
    return rule
