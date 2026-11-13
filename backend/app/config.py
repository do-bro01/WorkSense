"""설정 파일과 경로."""

import os
from pathlib import Path

import yaml

from backend.app.analysis.environment import Band, MetricRule
from backend.app.analysis.posture import ClassifyRule, LookingDownRule, PostureRule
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
            head_top_ratio_max=float(cls["rule"]["head_top_ratio_max"]),
            head_pitch_delta_deg_max=float(cls["rule"]["head_pitch_delta_deg_max"]),
        ),
        looking_down=LookingDownRule(
            caution_after_min=float(raw.get("looking_down", {}).get("caution_after_min", 20)),
            recover_sec=float(raw.get("looking_down", {}).get("recover_sec", 30)),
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


DEFAULT_CONTEXT_CONFIG = ROOT / "backend" / "config" / "context.yaml"


def load_context_config(path: Path = DEFAULT_CONTEXT_CONFIG):
    from backend.app.analysis.context import ContextConfig, InterventionConfig, IssueConfig, Requirement, Rule
    from backend.app.schemas import IssueType, Severity, Trend

    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    rules = []
    for item in raw["rules"]:
        require = tuple(
            Requirement(
                type=IssueType(r["type"]),
                min_severity=Severity(r["min_severity"]) if "min_severity" in r else None,
                state=r.get("state"),
                trend=Trend(r["trend"]) if "trend" in r else None,
                min_since_min=float(r["min_since_min"]) if "min_since_min" in r else None,
            )
            for r in item["require"]
        )
        if not require:
            raise ValueError(f"규칙 {item['id']}에 require가 없다")
        rules.append(
            Rule(
                id=item["id"],
                action=item["action"],
                message=item["message"],
                cooldown_min=float(item["cooldown_min"]),
                require=require,
                min_work_min=float(item.get("min_work_min", 0)),
            )
        )
    ids = [r.id for r in rules]
    if len(ids) != len(set(ids)):
        raise ValueError("규칙 id가 겹친다")
    issues = raw["issues"]
    return ContextConfig(
        issues=IssueConfig(
            sitting_caution_min=float(issues["sitting_caution_min"]),
            sitting_warning_min=float(issues["sitting_warning_min"]),
            co2_trend_window_min=float(issues["co2_trend_window_min"]),
            co2_trend_ppm_per_min=float(issues["co2_trend_ppm_per_min"]),
        ),
        global_cooldown_min=float(raw["notify"]["global_cooldown_min"]),
        snooze_min=float(raw["notify"].get("snooze_min", 10)),
        rules=tuple(rules),
        interventions=InterventionConfig(
            window_min=float(raw["interventions"]["window_min"]),
            co2_drop_ppm=float(raw["interventions"]["co2_drop_ppm"]),
            ignore_streak=int(raw["interventions"]["ignore_streak"]),
            cooldown_multiplier=float(raw["interventions"]["cooldown_multiplier"]),
            max_multiplier=float(raw["interventions"]["max_multiplier"]),
            escalate_co2_ppm=float(raw["interventions"].get("escalate_co2_ppm", 500)),
        ),
    )


def load_sensor_stale_sec(path: Path = DEFAULT_ENVIRONMENT_CONFIG) -> float:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return float(raw.get("connection", {}).get("sensor_stale_sec", 60))


def load_control_auto_resume_min(path: Path = DEFAULT_CONTEXT_CONFIG) -> float:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return float(raw.get("control", {}).get("auto_resume_min", 60))
