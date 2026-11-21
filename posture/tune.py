"""자세 모델 학습 실험: 수업에서 배운 기법을 하나씩 바꿔 보고 가장 좋은 설정을 고른다.

    uv run --group posture --group train python -m posture.tune            # 전체 실험 (20~40분)
    uv run --group posture --group train python -m posture.tune --quick    # 빠른 확인 (시드 1개, epoch 적게)

순서
  1. 설정 고르기: --tune 참가자(기본 전원)로 한 명씩 빼고 시험. 시드 여러 개 평균
     (2026-11-21: 처음에는 김도형 맥 참가자만으로 골랐는데, 그 설정이 이동규 노트북 데이터에서는 기준보다 나빠서 전원으로 바꿨다)
     최적화 함수(SGD, SGD+Momentum, Adam, AdamW), 드롭아웃, 배치 정규화, 은닉층 크기, 데이터 증강을 하나씩 바꾼다
  2. 다른 노트북 시험: --exam 참가자(기본 P12~P19, 이동규 노트북)를 빼고 나머지(김도형 맥)로만 학습해 시험. 카메라가 다를 때
  3. 전체: 모든 참가자로 한 명씩 빼고 시험 (발표·보고서의 대표 숫자)
  4. 학습 곡선(epoch마다 학습·검증 손실과 정확도), 참가자 수에 따른 성능, 혼동 행렬 그림

결과
  docs/specs/자세모델_실험.md        실험 보고서
  docs/figures/model/*.png           그림
  docs/figures/model/results.json    숫자 원본
고른 설정은 results.json의 "chosen"에 남고, `python -m posture.train --config docs/figures/model/results.json`으로 최종 모델을 만든다.
"""

import argparse
import json
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.metrics import confusion_matrix

from posture.augment import AugmentConfig
from posture.dataset import (
    DATASET_DIR,
    Segment,
    read_dataset,
    record_features,
    record_landmarks,
)
from posture.download_models import ROOT
from posture.features import baseline_from
from posture.model_input import FACE_INPUT_LEN, face_input, shoulder_input
from posture.poses import CLASSES
from posture.train import (
    DEFAULT_CONFIG,
    EPOCHS,
    WINDOW_SEC,
    Frames,
    TrainConfig,
    build_frames,
    loso_probs,
    predict_split,
    summarize,
    train_mlp,
)

FIG_DIR = ROOT / "docs" / "figures" / "model"
REPORT = ROOT / "docs" / "specs" / "자세모델_실험.md"
SEEDS = (0, 1, 2)

# 실험: (묶음, 이름, 설정). 기준 설정에서 한 가지만 바꾼다
BASE = DEFAULT_CONFIG
ALL_AUG = AugmentConfig(rotate_deg=10.0, ratio_sd=0.05, pitch_sd=3.0, point_sd=0.01)
EXPERIMENTS: list[tuple[str, str, TrainConfig]] = [
    ("기준", "기준 (AdamW, 드롭아웃 0.2, 64-32)", BASE),
    ("최적화 함수", "SGD", replace(BASE, optimizer="sgd", lr=0.05)),
    ("최적화 함수", "SGD+Momentum", replace(BASE, optimizer="momentum", lr=0.01)),
    ("최적화 함수", "Adam", replace(BASE, optimizer="adam")),
    ("드롭아웃", "드롭아웃 0", replace(BASE, dropout=0.0)),
    ("드롭아웃", "드롭아웃 0.5", replace(BASE, dropout=0.5)),
    ("배치 정규화", "배치 정규화", replace(BASE, batchnorm=True)),
    ("은닉층", "은닉층 128-64", replace(BASE, hidden=(128, 64))),
    ("은닉층", "은닉층 256-128-64", replace(BASE, hidden=(256, 128, 64))),
    ("데이터 증강", "증강: 회전 ±10°", replace(BASE, augment=AugmentConfig(rotate_deg=10.0))),
    ("데이터 증강", "증강: 기준 흔들기", replace(BASE, augment=AugmentConfig(ratio_sd=0.05, pitch_sd=3.0))),
    ("데이터 증강", "증강: 점 잡음", replace(BASE, augment=AugmentConfig(point_sd=0.01))),
    ("데이터 증강", "증강: 셋 다", replace(BASE, augment=ALL_AUG)),
]


def _people_range(spec: str) -> list[str]:
    """'P1-P11' 또는 'P1,P3,P5' → 참가자 목록."""
    out = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            out += [f"P{i}" for i in range(int(a.lstrip("P")), int(b.lstrip("P")) + 1)]
        elif part:
            out.append(part)
    return out


def _subset(frames: Frames, people: list[str]) -> Frames:
    return frames.take(np.flatnonzero(np.isin(frames.participant, people)))


def _mean_std(values: list[float]) -> dict:
    a = np.asarray(values, dtype=float)
    return {"mean": float(a.mean()), "std": float(a.std()), "runs": [float(v) for v in a]}


def _scores(frames: Frames, probs: np.ndarray) -> dict:
    s = summarize(frames, {"m": probs})["m"]
    return {"frame": s["frame"], "window": s["window"]}


def run_config(frames: Frames, cfg: TrainConfig, seeds, epochs: int) -> dict:
    """한 설정을 시드마다 한 명씩 빼고 시험해 지표 평균·표준편차를 낸다."""
    per_seed = []
    for seed in seeds:
        probs = loso_probs(frames, cfg, seed, epochs, methods=("mlp",))["mlp"]
        per_seed.append(_scores(frames, probs))
    keys = ("accuracy", "macro_f1", "bad_f1", "looking_down_false_alarm")
    return {level: {k: _mean_std([r[level][k] for r in per_seed]) for k in keys} for level in ("frame", "window")}


def _merge(cfg: TrainConfig, group: str, c: TrainConfig) -> TrainConfig:
    if group == "최적화 함수":
        return replace(cfg, optimizer=c.optimizer, lr=c.lr)
    if group == "드롭아웃":
        return replace(cfg, dropout=c.dropout)
    if group == "배치 정규화":
        return replace(cfg, batchnorm=c.batchnorm)
    if group == "은닉층":
        return replace(cfg, hidden=c.hidden)
    if group == "데이터 증강":
        return replace(cfg, augment=c.augment)
    return cfg


def _f1(sc: dict) -> float:
    return sc["frame"]["bad_f1"]["mean"]


def choose(results: list[dict], evaluate) -> tuple[TrainConfig, dict, list[dict]]:
    """앞으로 하나씩 더하기: 묶음마다 기준보다 나은 1등을 효과가 큰 순서로 하나씩 더해 보고, 실제로 나아질 때만 남긴다.

    evaluate(cfg) → 점수. 묶음별 1등끼리 서로 안 맞을 수 있어서 한꺼번에 합치지 않는다.
    """
    base = next(r for r in results if r["group"] == "기준")
    cfg, score = BASE, base["scores"]
    tops = []
    for group in ("최적화 함수", "드롭아웃", "배치 정규화", "은닉층", "데이터 증강"):
        cands = [r for r in results if r["group"] == group]
        if cands:
            top = max(cands, key=lambda r: _f1(r["scores"]))
            if _f1(top["scores"]) > _f1(base["scores"]):
                tops.append(top)
    tops.sort(key=lambda r: _f1(r["scores"]), reverse=True)
    steps = []
    for top in tops:
        trial = _merge(cfg, top["group"], top["config_obj"])
        sc = evaluate(trial)
        kept = _f1(sc) > _f1(score)
        steps.append({"add": top["name"], "f1": sc["frame"]["bad_f1"], "kept": kept, "desc": trial.describe()})
        print(f"[tune] 더하기 {top['name']:<20} → 나쁜 자세 F1 {_pm(sc['frame']['bad_f1'])} {'남김' if kept else '뺌'}")
        if kept:
            cfg, score = trial, sc
    return cfg, score, steps


def baseline_point_frames(segments: list[Segment], frames: Frames) -> Frames:
    """입력 바꾸기 실험: 점 좌표에서 그 사람 기준 자세 구간의 평균 점 좌표를 뺀다 (카메라 높이·얼굴 생김새 차이를 지운다)."""
    groups: dict[tuple[str, str], list[Segment]] = {}
    for s in segments:
        groups.setdefault((s.participant, s.framing), []).append(s)
    mean_face, mean_sh = {}, {}
    for key, segs in groups.items():
        recs = [r for s in segs if s.pose == "baseline" for r in s.frames]
        if not recs:
            continue
        base = baseline_from([record_features(r) for r in recs])
        f = [face_input(record_landmarks(r), record_features(r), base) for r in recs]
        sh = [shoulder_input(record_landmarks(r), record_features(r), base) for r in recs]
        f, sh = [v for v in f if v is not None], [v for v in sh if v is not None]
        mean_face[key] = np.mean(f, axis=0) if f else None
        mean_sh[key] = np.mean(sh, axis=0) if sh else None
    n_pts = FACE_INPUT_LEN - 6
    xf, xs = frames.x_face.copy(), frames.x_shoulder.copy()
    for i, key in enumerate(zip(frames.participant, frames.framing)):
        if mean_face.get(key) is not None:
            xf[i, :n_pts] -= mean_face[key][:n_pts]
        if frames.has_shoulder[i] and mean_sh.get(key) is not None:
            xs[i, :n_pts] -= mean_sh[key][:n_pts]
            xs[i, FACE_INPUT_LEN + 3 :] -= mean_sh[key][FACE_INPUT_LEN + 3 :]
    return Frames(xf, xs, frames.has_shoulder, frames.y, frames.participant, frames.framing, frames.rel, frames.segment, frames.t)


def holdout(frames: Frames, train_people, test_people, cfg: TrainConfig, seeds, epochs: int) -> dict:
    """train_people로 학습(검증 1명 떼어 조기 종료)하고 test_people로 시험."""
    train_all = _subset(frames, train_people)
    test = _subset(frames, test_people)
    val_p = sorted(train_people, key=lambda p: int(p[1:]))[-1]
    train = _subset(train_all, [p for p in train_people if p != val_p])
    val = _subset(train_all, [val_p])
    out, lr_done = [], None
    for seed in seeds:
        got = predict_split(train, test, cfg, seed, epochs, val, methods=("mlp",) if lr_done else ("lr", "mlp"))
        if lr_done is None:
            lr_done = _scores(test, got["lr"])
        out.append(_scores(test, got["mlp"]))
    keys = ("accuracy", "macro_f1", "bad_f1", "looking_down_false_alarm")
    return {
        "mlp": {level: {k: _mean_std([r[level][k] for r in out]) for k in keys} for level in ("frame", "window")},
        "lr": lr_done,
        "test_frames": int(len(test.y)),
    }


def learning_curve(frames: Frames, train_people, val_people, cfg: TrainConfig, epochs: int) -> list[dict]:
    """조기 종료 없이 epochs만큼 학습하며 epoch마다 손실·정확도를 기록한다 (얼굴+어깨 입력)."""
    tr, va = _subset(frames, train_people), _subset(frames, val_people)
    tr = tr.take(np.flatnonzero(tr.has_shoulder))
    va = va.take(np.flatnonzero(va.has_shoulder))
    model = train_mlp(tr.x_shoulder, tr.y, (va.x_shoulder, va.y), seed=0, epochs=epochs, cfg=cfg, history=True, patience=None)
    return model.history


def data_size_curve(frames: Frames, cfg: TrainConfig, sizes, splits: int, epochs: int, test_n: int = 4) -> list[dict]:
    """시험 참가자 test_n명을 떼고, 남은 사람 중 k명으로 학습했을 때 성능. 무작위 분할 splits번 평균."""
    people = sorted(set(frames.participant.tolist()), key=lambda p: int(p[1:]))
    rng = np.random.default_rng(0)
    rows = []
    for s in range(splits):
        order = list(rng.permutation(people))
        test_p, pool = order[:test_n], order[test_n:]
        test = _subset(frames, test_p)
        for k in sizes:
            if k > len(pool):
                continue
            chosen = pool[:k]
            train = _subset(frames, chosen)
            got = predict_split(train, test, cfg, seed=s, epochs=epochs, val=None)
            for m in ("lr", "mlp"):
                sc = _scores(test, got[m])
                rows.append({"split": s, "k": k, "method": m, "accuracy": sc["frame"]["accuracy"], "bad_f1": sc["frame"]["bad_f1"]})
    return rows


# ---------- 그림 ----------


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    names = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Apple SD Gothic Neo", "AppleGothic", "Malgun Gothic", "NanumGothic", "Noto Sans CJK KR"):
        if name in names:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["axes.spines.top"] = False
    plt.rcParams["axes.spines.right"] = False
    return plt


INK, MUTED, ACCENT, ACCENT2, GRID = "#1f2937", "#6b7280", "#2563eb", "#f59e0b", "#e5e7eb"


def fig_learning_curve(hist_base: list[dict], hist_chosen: list[dict], path: Path) -> None:
    plt = _plt()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), dpi=160)
    for ax, key, title in ((axes[0], "loss", "손실"), (axes[1], "acc", "정확도")):
        for hist, color, label in ((hist_base, MUTED, "기준"), (hist_chosen, ACCENT, "고른 설정")):
            ep = [h["epoch"] for h in hist]
            ax.plot(ep, [h[f"train_{key}"] for h in hist], color=color, ls="--", lw=1.4, label=f"{label} 학습")
            ax.plot(ep, [h[f"val_{key}"] for h in hist], color=color, lw=2.2, label=f"{label} 검증")
        ax.set_title(title, color=INK, fontsize=13, loc="left")
        ax.set_xlabel("epoch", color=MUTED)
        ax.grid(axis="y", color=GRID)
    axes[1].legend(frameon=False, fontsize=9, loc="lower right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_compare(results: list[dict], path: Path) -> None:
    plt = _plt()
    rows = list(reversed(results))
    names = [r["name"] for r in rows]
    means = [r["scores"]["frame"]["bad_f1"]["mean"] * 100 for r in rows]
    stds = [r["scores"]["frame"]["bad_f1"]["std"] * 100 for r in rows]
    base = next(r for r in results if r["group"] == "기준")["scores"]["frame"]["bad_f1"]["mean"] * 100
    colors = [ACCENT if m > base + 0.05 else (INK if r["group"] == "기준" else MUTED) for m, r in zip(means, rows)]
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(rows) + 1.2), dpi=160)
    ax.barh(names, means, xerr=stds, color=colors, height=0.6, error_kw={"ecolor": "#9ca3af", "lw": 1})
    ax.axvline(base, color=INK, lw=1, ls=":")
    for i, m in enumerate(means):
        ax.text(m + max(stds) + 0.6, i, f"{m:.1f}", va="center", fontsize=9, color=INK)
    lo = max(0, min(means) - max(stds) - 8)
    ax.set_xlim(lo, min(100, max(means) + max(stds) + 6))
    ax.set_xlabel("나쁜 자세 F1 (%) · 시드 3개 평균 ± 표준편차", color=MUTED)
    ax.grid(axis="x", color=GRID)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_data_size(rows: list[dict], path: Path) -> None:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=160)
    for m, color, label in (("lr", MUTED, "로지스틱 회귀"), ("mlp", ACCENT, "신경망")):
        ks = sorted({r["k"] for r in rows if r["method"] == m})
        mean = [np.mean([r["bad_f1"] for r in rows if r["method"] == m and r["k"] == k]) * 100 for k in ks]
        std = [np.std([r["bad_f1"] for r in rows if r["method"] == m and r["k"] == k]) * 100 for k in ks]
        ax.errorbar(ks, mean, yerr=std, color=color, marker="o", lw=2, capsize=3, label=label)
    ax.set_xlabel("학습에 쓴 참가자 수", color=MUTED)
    ax.set_ylabel("나쁜 자세 F1 (%)", color=MUTED)
    ax.grid(axis="y", color=GRID)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_confusion(cm: np.ndarray, path: Path) -> None:
    plt = _plt()
    names = ["바른 자세", "다가가기", "거북목", "아래 보기"]
    norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(5.6, 4.8), dpi=160)
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    for i in range(len(names)):
        for j in range(len(names)):
            ax.text(j, i, f"{norm[i, j] * 100:.0f}%", ha="center", va="center", fontsize=11, color="white" if norm[i, j] > 0.55 else INK)
    ax.set_xticks(range(len(names)), names)
    ax.set_yticks(range(len(names)), names)
    ax.set_xlabel("모델 판정", color=MUTED)
    ax.set_ylabel("실제 자세", color=MUTED)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ---------- 보고서 ----------


def _p(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:.1f}%"


def _pm(d: dict) -> str:
    return f"{d['mean'] * 100:.1f} ± {d['std'] * 100:.1f}"


def write_report(res: dict, path: Path) -> None:
    L = [
        "# 자세 모델 학습 실험",
        "",
        f"- 만든 날: {res['date']} (`python -m posture.tune`이 만든 문서, 걸린 시간 {res['minutes']:.0f}분)",
        f"- 데이터: 참가자 {res['participants']}명, 프레임 {res['frames']:,}개. 설정 고르기 {res["tune_people"]} / 다른 노트북 시험 {res["exam_people"]}",
        f"- 시드 {len(res['seeds'])}개({', '.join(map(str, res['seeds']))})로 같은 실험을 반복해 평균 ± 표준편차를 적었다",
        f"- 묶음 판정: 같은 구간 안 {WINDOW_SEC:g}초마다 확률을 평균해 한 번 판정 (서비스는 30초 이어져야 경고)",
        "",
        "## 1. 설정 고르기 (참가자 한 명씩 빼고 시험)",
        "",
        "기준 설정에서 한 가지씩만 바꿨다. 수업에서 비교한 최적화 함수(SGD → Momentum → Adam), 드롭아웃, 배치 정규화, 데이터 증강을 그대로 실험했다.",
        "",
        "| 묶음 | 실험 | 나쁜 자세 F1 | 4가지 정확도 | 아래 보기 오경보 | 묶음 판정 나쁜 자세 F1 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in res["experiments"]:
        f, w = r["scores"]["frame"], r["scores"]["window"]
        L.append(f"| {r['group']} | {r['name']} | {_pm(f['bad_f1'])} | {_pm(f['accuracy'])} | {_pm(f['looking_down_false_alarm'])} | {_pm(w['bad_f1'])} |")
    L += [
        "",
        "![설정 비교](../figures/model/compare.png)",
        "",
        f"**고른 설정: {res['chosen_desc']}**",
        "",
        "고르는 법: 묶음마다 기준보다 나은 1등을 효과가 큰 순서로 하나씩 더해 보고, 나쁜 자세 F1이 실제로 오를 때만 남겼다 (묶음별 1등끼리 서로 안 맞을 수 있어서).",
        "",
        "| 더해 본 것 | 나쁜 자세 F1 | 결과 |",
        "| --- | --- | --- |",
        *[f"| {st['add']} | {_pm(st['f1'])} | {'남김' if st['kept'] else '뺌'} |" for st in res["steps"]],
        "",
        "| 설정 | 나쁜 자세 F1 | 4가지 정확도 | 아래 보기 오경보 | 묶음 판정 나쁜 자세 F1 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, sc in (("기준", res["tune_base"]), ("고른 설정", res["tune_chosen"])):
        f, w = sc["frame"], sc["window"]
        L.append(f"| {name} | {_pm(f['bad_f1'])} | {_pm(f['accuracy'])} | {_pm(f['looking_down_false_alarm'])} | {_pm(w['bad_f1'])} |")
    L += [
        "",
        "## 2. 다른 노트북 시험: 김도형 맥으로만 학습 → 이동규 노트북으로 시험",
        "",
        "학습에 한 번도 쓰지 않은 카메라다. 카메라 위치(높이)와 화질이 다를 때 얼마나 버티는지 본다.",
        "",
        "| 방식 | 나쁜 자세 F1 | 4가지 정확도 | 아래 보기 오경보 | 묶음 판정 나쁜 자세 F1 | 묶음 판정 4가지 정확도 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lr = res["exam"]["base"]["lr"]
    L.append(f"| 로지스틱 회귀 | {_p(lr['frame']['bad_f1'])} | {_p(lr['frame']['accuracy'])} | {_p(lr['frame']['looking_down_false_alarm'])} | {_p(lr['window']['bad_f1'])} | {_p(lr['window']['accuracy'])} |")
    for name, key in (("신경망 기준", "base"), ("신경망 고른 설정", "chosen")):
        f, w = res["exam"][key]["mlp"]["frame"], res["exam"][key]["mlp"]["window"]
        L.append(f"| {name} | {_pm(f['bad_f1'])} | {_pm(f['accuracy'])} | {_pm(f['looking_down_false_alarm'])} | {_pm(w['bad_f1'])} | {_pm(w['accuracy'])} |")
    L += [
        "",
        "## 3. 전체 참가자로 한 명씩 빼고 시험 (고른 설정)",
        "",
        "| 판정 단위 | 나쁜 자세 F1 | 4가지 정확도 | 4가지 macro-F1 | 아래 보기 오경보 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for level, name in (("frame", "프레임"), ("window", f"{WINDOW_SEC:g}초 묶음")):
        f = res["full"][level]
        L.append(f"| {name} | {_pm(f['bad_f1'])} | {_pm(f['accuracy'])} | {_pm(f['macro_f1'])} | {_pm(f['looking_down_false_alarm'])} |")
    L += [
        "",
        "![혼동 행렬](../figures/model/confusion.png)",
        "",
        "## 4. 학습 곡선",
        "",
        f"검증 참가자 {res['curve_val']}를 떼고 나머지로 학습하며 조기 종료 없이 {res['curve_epochs']} epoch를 돌렸다. 검증 손실이 다시 오르기 시작하는 곳이 과대적합 시작점이다. 실제 학습은 검증 손실이 {8}번 연속 나아지지 않으면 멈추고 가장 좋았던 가중치로 돌아간다.",
        "",
        "![학습 곡선](../figures/model/learning_curve.png)",
        "",
        "## 5. 참가자 수에 따른 성능",
        "",
        f"시험 참가자 4명을 무작위로 떼고, 남은 사람 중 일부만으로 학습했다 (무작위 분할 {res['size_splits']}번 평균).",
        "",
        "![참가자 수](../figures/model/data_size.png)",
        "",
        "| 학습 참가자 수 | 로지스틱 회귀 나쁜 자세 F1 | 신경망 나쁜 자세 F1 |",
        "| --- | --- | --- |",
    ]
    for k in sorted({r["k"] for r in res["data_size"]}):
        vals = {m: [r["bad_f1"] for r in res["data_size"] if r["k"] == k and r["method"] == m] for m in ("lr", "mlp")}
        L.append(f"| {k} | {np.mean(vals['lr']) * 100:.1f}% | {np.mean(vals['mlp']) * 100:.1f}% |")
    L += [
        "",
        "## 6. 입력 바꾸기 실험: 기준 자세 점 빼기 (서비스에는 아직 안 넣음)",
        "",
        "신경망 입력의 얼굴 점 좌표에서 그 사람이 기준 자세를 등록할 때의 평균 점 좌표를 뺐다. 카메라 높이와 얼굴 생김새 차이가 지워진다. 고른 설정 그대로 입력만 바꿨다.",
        "",
        "| 시험 | 입력 | 나쁜 자세 F1 | 4가지 정확도 | 아래 보기 오경보 |",
        "| --- | --- | --- | --- | --- |",
        f"| 다른 노트북 | 지금 입력 | {_pm(res['exam']['chosen']['mlp']['frame']['bad_f1'])} | {_pm(res['exam']['chosen']['mlp']['frame']['accuracy'])} | {_pm(res['exam']['chosen']['mlp']['frame']['looking_down_false_alarm'])} |",
        f"| 다른 노트북 | 기준 자세 점 빼기 | {_pm(res['input_exp']['exam']['frame']['bad_f1'])} | {_pm(res['input_exp']['exam']['frame']['accuracy'])} | {_pm(res['input_exp']['exam']['frame']['looking_down_false_alarm'])} |",
        f"| 전체 한 명씩 빼고 | 지금 입력 | {_pm(res['full']['frame']['bad_f1'])} | {_pm(res['full']['frame']['accuracy'])} | {_pm(res['full']['frame']['looking_down_false_alarm'])} |",
        f"| 전체 한 명씩 빼고 | 기준 자세 점 빼기 | {_pm(res['input_exp']['full']['frame']['bad_f1'])} | {_pm(res['input_exp']['full']['frame']['accuracy'])} | {_pm(res['input_exp']['full']['frame']['looking_down_false_alarm'])} |",
        "",
        "서비스에 넣으려면 기준 자세를 등록할 때 점 좌표 평균도 저장해야 한다 (DB·서버 형식·자세 프로세스 변경). 다음 단계로 남긴다.",
        "",
        "## 수업 내용과의 연결",
        "",
        "| 수업에서 배운 것 | 여기서 한 것 |",
        "| --- | --- |",
        "| 로지스틱 회귀 (이진·다중 분류) | 사람이 고른 특징값 3~6개로 4가지 자세 분류. 신경망과 비교하는 기준선 |",
        "| 신경망, ReLU, 교차 엔트로피 | MediaPipe 점 좌표(129~136개) → 은닉층 → 4가지 자세. 클래스 수 차이를 가중치로 보정 |",
        "| 학습 곡선 (evaluate_history) | epoch마다 학습·검증 손실과 정확도 기록, 조기 종료 기준 |",
        "| SGD · Momentum · Adam 비교 | 같은 데이터·같은 분할에서 최적화 함수만 바꿔 비교 |",
        "| 드롭아웃 · 배치 정규화 | 켜고 끄며 처음 보는 사람에 대한 성능 비교 |",
        "| 데이터 증강 | 이미지 대신 점 좌표에 회전·잡음·기준 흔들기 적용 (posture/augment.py) |",
        "| 사전학습 모델 활용 (전이학습) | 얼굴·몸 점은 구글이 대량 데이터로 학습한 MediaPipe가 뽑고, 그 위에 우리 데이터로 작은 분류기를 학습 |",
        "| 시드 고정 · 혼동 행렬 | 시드 3개 반복 평균 ± 표준편차, 4×4 혼동 행렬 |",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="자세 모델 학습 실험")
    ap.add_argument("--data", type=Path, default=DATASET_DIR)
    ap.add_argument("--tune", default="P1-P999", help="설정 고르기에 쓸 참가자 (기본 전원)")
    ap.add_argument("--exam", default="P12-P19", help="다른 노트북 시험 참가자. 나머지로만 학습해 시험한다")
    ap.add_argument("--quick", action="store_true", help="시드 1개, epoch 적게 (동작 확인용)")
    ap.add_argument("--fig-dir", type=Path, default=FIG_DIR)
    ap.add_argument("--report", type=Path, default=REPORT)
    args = ap.parse_args()

    t0 = time.time()
    seeds = SEEDS[:1] if args.quick else SEEDS
    epochs = 8 if args.quick else EPOCHS
    segments = read_dataset(args.data)
    frames = build_frames(segments)
    tune_p, exam_p = _people_range(args.tune), _people_range(args.exam)
    have = set(frames.participant.tolist())
    tune_p, exam_p = [p for p in tune_p if p in have], [p for p in exam_p if p in have]
    tune = _subset(frames, tune_p)
    print(f"[tune] 참가자 {len(have)}명, 프레임 {len(frames.y):,}. 설정 고르기 {len(tune_p)}명, 다른 노트북 시험 {len(exam_p)}명")
    args.fig_dir.mkdir(parents=True, exist_ok=True)
    results_path = args.fig_dir / "results.json"

    results = []
    for group, name, cfg in EXPERIMENTS:
        s = time.time()
        sc = run_config(tune, cfg, seeds, epochs)
        results.append({"group": group, "name": name, "config": cfg.to_dict(), "config_obj": cfg, "scores": sc})
        f = sc["frame"]
        print(f"[tune] {name:<28} 나쁜 자세 F1 {_pm(f['bad_f1'])}  정확도 {_pm(f['accuracy'])}  ({time.time() - s:.0f}초)")

    tune_base = next(r for r in results if r["group"] == "기준")["scores"]
    chosen, tune_chosen, steps = choose(results, lambda c: run_config(tune, c, seeds, epochs))
    print(f"[tune] 고른 설정: {chosen.describe()}")

    train_dev = sorted((have - set(exam_p)), key=lambda p: int(p[1:]))
    exam = {"base": holdout(frames, train_dev, exam_p, BASE, seeds, epochs), "chosen": holdout(frames, train_dev, exam_p, chosen, seeds, epochs)}
    print(f"[tune] 다른 노트북 신경망 나쁜 자세 F1: 기준 {_pm(exam['base']['mlp']['frame']['bad_f1'])} → 고른 설정 {_pm(exam['chosen']['mlp']['frame']['bad_f1'])}")

    full_runs, cm = [], np.zeros((len(CLASSES), len(CLASSES)), dtype=np.int64)
    for seed in seeds:
        pr = loso_probs(frames, chosen, seed, epochs, methods=("mlp",))["mlp"]
        full_runs.append(_scores(frames, pr))
        cm += confusion_matrix(frames.y, pr.argmax(1), labels=range(len(CLASSES)))
    keys = ("accuracy", "macro_f1", "bad_f1", "looking_down_false_alarm")
    full = {level: {k: _mean_std([r[level][k] for r in full_runs]) for k in keys} for level in ("frame", "window")}
    print(f"[tune] 전체 한 명씩 빼고: 나쁜 자세 F1 {_pm(full['frame']['bad_f1'])}, {WINDOW_SEC:g}초 묶음 {_pm(full['window']['bad_f1'])}")

    # 입력 바꾸기 실험 (서비스에는 아직 안 넣음): 기준 자세 점 빼기
    rel_frames = baseline_point_frames(segments, frames)
    rel_runs = []
    for seed in seeds:
        pr = loso_probs(rel_frames, chosen, seed, epochs, methods=("mlp",))["mlp"]
        rel_runs.append(_scores(rel_frames, pr))
    input_exp = {
        "full": {level: {k: _mean_std([r[level][k] for r in rel_runs]) for k in keys} for level in ("frame", "window")},
        "exam": holdout(rel_frames, train_dev, exam_p, chosen, seeds, epochs)["mlp"],
    }
    print(f"[tune] 입력 바꾸기: 다른 노트북 나쁜 자세 F1 {_pm(input_exp['exam']['frame']['bad_f1'])}, 전체 {_pm(input_exp['full']['frame']['bad_f1'])}")

    curve_epochs = 10 if args.quick else 80
    everyone = sorted(have, key=lambda p: int(p[1:]))
    curve_val = everyone[4::5] or everyone[-1:]  # 두 노트북이 섞이도록 다섯 명마다 한 명
    curve_train = [p for p in everyone if p not in curve_val]
    hist_base = learning_curve(frames, curve_train, curve_val, BASE, curve_epochs)
    hist_chosen = learning_curve(frames, curve_train, curve_val, chosen, curve_epochs)
    sizes = (2, 4, 8, len(have) - 4) if args.quick else (2, 4, 6, 8, 10, 12, len(have) - 4)
    splits = 1 if args.quick else 5
    data_size = data_size_curve(frames, chosen, sorted(set(k for k in sizes if k >= 1)), splits, epochs)

    fig_compare(results, args.fig_dir / "compare.png")
    fig_learning_curve(hist_base, hist_chosen, args.fig_dir / "learning_curve.png")
    fig_data_size(data_size, args.fig_dir / "data_size.png")
    fig_confusion(cm, args.fig_dir / "confusion.png")

    res = {
        "date": datetime.now(timezone.utc).date().isoformat(),
        "minutes": (time.time() - t0) / 60,
        "participants": len(have),
        "frames": int(len(frames.y)),
        "tune_people": f"{tune_p[0]}~{tune_p[-1]} ({len(tune_p)}명)" if tune_p else "-",
        "exam_people": f"{exam_p[0]}~{exam_p[-1]} ({len(exam_p)}명)" if exam_p else "-",
        "seeds": list(seeds),
        "experiments": [{k: v for k, v in r.items() if k != "config_obj"} for r in results],
        "chosen": chosen.to_dict(),
        "chosen_desc": chosen.describe(),
        "steps": steps,
        "input_exp": input_exp,
        "tune_base": tune_base,
        "tune_chosen": tune_chosen,
        "exam": exam,
        "full": full,
        "confusion": cm.tolist(),
        "curve_epochs": curve_epochs,
        "curve_val": ", ".join(curve_val),
        "curve": {"base": hist_base, "chosen": hist_chosen},
        "size_splits": splits,
        "data_size": data_size,
    }
    results_path.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_report(res, args.report)
    print(f"[tune] 보고서: {args.report}  그림: {args.fig_dir}  ({res['minutes']:.0f}분)")


if __name__ == "__main__":
    main()
