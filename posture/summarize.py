"""M1 실험 기록(JSONL)을 자세별 통계 표로 만든다. PR 설명에 그대로 붙인다.

    uv run python -m posture.summarize data/experiments

절대값 표와 함께, 바른 자세(good) 평균을 기준으로 서버가 받는 형태(비율·차이)로 바꾼 표도 만든다.
"""

import argparse
import json
import statistics
from pathlib import Path

from posture.poses import POSES

FEATURES = ["face_scale", "neck", "head_pitch_deg", "shoulder_height", "shoulder_tilt_deg", "head_top"]

# 서버로 보낼 때의 이름과 계산 방식 (docs/데이터형식.md 2번). head_top은 실험용 이름이다.
RELATIVE = {
    "face_scale": ("face_scale_ratio", "ratio"),
    "neck": ("neck_ratio", "ratio"),
    "head_pitch_deg": ("head_pitch_delta_deg", "diff"),
    "shoulder_height": ("shoulder_height_ratio", "ratio"),
    "shoulder_tilt_deg": ("shoulder_tilt_delta_deg", "diff"),
    "head_top": ("head_top_ratio", "ratio"),
}


def load(paths: list[Path]) -> list[dict]:
    """파일 또는 폴더(안의 *.jsonl 전부). 윈도우 PowerShell은 *.jsonl을 펼쳐 주지 않아서 폴더도 받는다."""
    files = [f for p in paths for f in (sorted(p.glob("*.jsonl")) if p.is_dir() else [p])]
    records = []
    for path in files:
        with path.open(encoding="utf-8") as f:
            records += [json.loads(line) for line in f if line.strip()]
    return records


def stats(records: list[dict]) -> dict:
    """자세별 기록 수, 쓸 수 있는 프레임 수, 특징값별 평균·표준편차·최소·최대. 값이 없는 프레임은 건너뛴다."""
    out: dict = {}
    for r in records:
        pose = out.setdefault(r["pose"], {"n": 0, "usable": 0, "values": {k: [] for k in FEATURES}})
        pose["n"] += 1
        if r.get("status") != "ok" or not r.get("features"):
            continue
        pose["usable"] += 1
        for k in FEATURES:
            v = r["features"].get(k)
            if v is not None:
                pose["values"][k].append(v)

    for pose in out.values():
        values = pose.pop("values")
        pose["features"] = {
            k: {
                "mean": statistics.fmean(vs),
                "std": statistics.stdev(vs) if len(vs) > 1 else 0.0,
                "min": min(vs),
                "max": max(vs),
            }
            for k, vs in values.items()
            if vs
        }
    return out


def relative_to_good(s: dict) -> dict:
    """각 자세의 평균을 good 평균 대비 비율·차이로. calibration 기준값이 good 평균이라고 보는 것과 같다."""
    if "good" not in s:
        raise ValueError("바른 자세(good) 기록이 있어야 기준을 잡을 수 있다")
    base = s["good"]["features"]
    out = {}
    for pose, p in s.items():
        row = {}
        for k, (name, kind) in RELATIVE.items():
            if k not in p["features"] or k not in base:
                continue
            mean, ref = p["features"][k]["mean"], base[k]["mean"]
            row[name] = mean / ref if kind == "ratio" else mean - ref
        out[pose] = row
    return out


def _ordered(s: dict) -> list[str]:
    return [p for p in POSES if p in s] + sorted(p for p in s if p not in POSES)


def to_markdown(s: dict) -> str:
    lines = ["### 절대값 (평균 ± 표준편차, [최소, 최대])", ""]
    lines.append("| 자세 | 프레임 (사용/전체) | " + " | ".join(FEATURES) + " |")
    lines.append("| --- | --- |" + " --- |" * len(FEATURES))
    for pose in _ordered(s):
        p = s[pose]
        cells = []
        for k in FEATURES:
            f = p["features"].get(k)
            cells.append(f"{f['mean']:.3f} ± {f['std']:.3f} [{f['min']:.3f}, {f['max']:.3f}]" if f else "-")
        lines.append(f"| {pose} {POSES.get(pose, '')} | {p['usable']}/{p['n']} | " + " | ".join(cells) + " |")

    if "good" in s:
        rel = relative_to_good(s)
        names = [name for name, _ in RELATIVE.values()]
        lines += ["", "### 바른 자세 평균 대비 (비율은 1.0, 차이는 0이 기준)", ""]
        lines.append("| 자세 | " + " | ".join(names) + " |")
        lines.append("| --- |" + " --- |" * len(names))
        for pose in _ordered(s):
            cells = [f"{rel[pose][n]:.3f}" if n in rel[pose] else "-" for n in names]
            lines.append(f"| {pose} {POSES.get(pose, '')} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="M1 실험 기록을 표로 만든다")
    parser.add_argument("files", nargs="+", type=Path, help="JSONL 파일 또는 폴더 (예: data/experiments)")
    args = parser.parse_args()
    print(to_markdown(stats(load(args.files))))


if __name__ == "__main__":
    main()
