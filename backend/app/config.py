"""설정 파일과 경로."""

import os
from pathlib import Path

import yaml

from backend.app.analysis.environment import Band, MetricRule

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "data" / "worksense.db"
DEFAULT_ENVIRONMENT_CONFIG = ROOT / "backend" / "config" / "environment.yaml"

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
