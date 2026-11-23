"""자세 모델 추가 평가: 화면 각도를 바꾼 구간, 얼굴 모델만 쓸 때, 노트북별 성능.

    uv run --group posture --group train python scripts/posture_eval_extra.py

`python -m posture.tune`이 고른 설정(docs/figures/model/results.json의 chosen)으로 참가자 한 명씩 빼고 시험한다.
결과는 docs/specs/자세모델_추가평가.md와 docs/figures/model/extra.json에 쓴다.

- 화면 각도 구간: 수집 안내가 각 60초 구간의 20초쯤 화면을 젖히고 40초쯤 세우게 한다. 그래서 20~40초 프레임을 "각도를 바꾼 구간"으로 본다
- 얼굴 모델만: 어깨가 화면 밖일 때 쓰는 모델을 모든 프레임에 썼을 때. 기본은 어깨가 보이면 얼굴+어깨 모델
- 노트북별: P12~P19 이동규 노트북, 나머지(P1~P11, P20~) 김도형 맥 (참가자 번호 변경 2026-11-21)
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from posture.dataset import DATASET_DIR, read_dataset  # noqa: E402
from posture.train import (  # noqa: E402
    BAD_IDX,
    FACE_REL,
    MIN_SHOULDER_FRAMES,
    SHOULDER_REL,
    _lr_proba,
    _metrics,
    _rel_matrix,
    _train_lr,
    build_frames,
    load_config,
    predict_proba,
    rule_is_bad,
    train_mlp,
)

RESULTS = ROOT / "docs" / "figures" / "model" / "results.json"
OUT_JSON = ROOT / "docs" / "figures" / "model" / "extra.json"
REPORT = ROOT / "docs" / "specs" / "자세모델_추가평가.md"
ANGLE_FROM, ANGLE_TO = 20.0, 40.0
LAPTOP = {f"P{i}" for i in range(12, 20)}  # 이동규 노트북. 나머지는 김도형 맥


def main() -> None:
    cfg = load_config(RESULTS)
    frames = build_frames(read_dataset(DATASET_DIR))
    people = sorted(set(frames.participant.tolist()), key=lambda p: int(p[1:]))
    n = len(frames.y)
    face_mlp, both_mlp = np.zeros((n, 4)), np.zeros((n, 4))
    lr = np.zeros((n, 4))
    for held in people:
        test_idx = np.flatnonzero(frames.participant == held)
        others = [p for p in people if p != held]
        val_p = others[0]
        tr = frames.take(np.flatnonzero((frames.participant != held) & (frames.participant != val_p)))
        va = frames.take(np.flatnonzero(frames.participant == val_p))
        te = frames.take(test_idx)
        fm = train_mlp(tr.x_face, tr.y, (va.x_face, va.y), 0, cfg=cfg)
        face_mlp[test_idx] = predict_proba(fm, te.x_face)
        both_mlp[test_idx] = face_mlp[test_idx]
        flr = _train_lr(_rel_matrix(tr.rel, FACE_REL), tr.y)
        lr[test_idx] = _lr_proba(flr, _rel_matrix(te.rel, FACE_REL))
        sh = tr.has_shoulder
        if sh.sum() >= MIN_SHOULDER_FRAMES and te.has_shoulder.any():
            vs = va.has_shoulder
            sm = train_mlp(tr.x_shoulder[sh], tr.y[sh], (va.x_shoulder[vs], va.y[vs]), 0, cfg=cfg)
            idx = np.flatnonzero(te.has_shoulder)
            both_mlp[test_idx[idx]] = predict_proba(sm, te.x_shoulder[idx])
            slr = _train_lr(_rel_matrix([tr.rel[i] for i in np.flatnonzero(sh)], SHOULDER_REL), tr.y[sh])
            lr[test_idx[idx]] = _lr_proba(slr, _rel_matrix([te.rel[i] for i in idx], SHOULDER_REL))
        print(f"[extra] {held} 끝", flush=True)

    rule = np.asarray([rule_is_bad(r) for r in frames.rel], dtype=bool)
    y = frames.y

    def m(mask, probs=None, bad=None):
        if probs is not None:
            pred = probs.argmax(1)
            return _metrics(y[mask], pred[mask], np.isin(pred[mask], BAD_IDX))
        return _metrics(y[mask], None, bad[mask])

    everything = np.ones(n, dtype=bool)
    angle = (frames.t >= ANGLE_FROM) & (frames.t < ANGLE_TO)
    mac = ~np.isin(frames.participant, list(LAPTOP))
    shoulder = frames.has_shoulder
    res = {
        "config": cfg.describe(),
        "frames": int(n),
        "angle_frames": int(angle.sum()),
        "overall": {"rule": m(everything, bad=rule), "lr": m(everything, lr), "mlp": m(everything, both_mlp)},
        "angle": {"rule": m(angle, bad=rule), "lr": m(angle, lr), "mlp": m(angle, both_mlp)},
        "steady": {"rule": m(~angle, bad=rule), "lr": m(~angle, lr), "mlp": m(~angle, both_mlp)},
        "face_only": m(everything, face_mlp),
        "face_shoulder_on_shoulder_frames": m(shoulder, both_mlp),
        "face_only_on_shoulder_frames": m(shoulder, face_mlp),
        "device": {"mac": m(mac, both_mlp), "laptop": m(~mac, both_mlp)},
    }
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def p(v):
        return "-" if v is None else f"{v * 100:.1f}%"

    def row(name, d):
        return f"| {name} | {p(d['bad_f1'])} | {p(d['accuracy'])} | {p(d['macro_f1'])} | {p(d['looking_down_false_alarm'])} |"

    head = ["| 구분 | 나쁜 자세 F1 | 4가지 정확도 | 4가지 macro-F1 | 아래 보기 오경보 |", "| --- | --- | --- | --- | --- |"]
    L = [
        "# 자세 모델 추가 평가",
        "",
        "`scripts/posture_eval_extra.py`가 만든 문서. 참가자 한 명씩 빼고 시험 (시드 0).",
        f"- 신경망 학습 설정: {res['config']}",
        f"- 프레임 {n:,}개 중 화면 각도를 바꾼 구간(각 구간 {ANGLE_FROM:g}~{ANGLE_TO:g}초) {res['angle_frames']:,}개",
        "",
        "## 화면 각도를 바꾼 구간",
        "",
        *head,
    ]
    for key, name in (("rule", "규칙"), ("lr", "로지스틱 회귀"), ("mlp", "신경망")):
        L.append(row(f"{name} · 전체", res["overall"][key]))
        L.append(row(f"{name} · 각도 바꾼 구간", res["angle"][key]))
    L += ["", "## 얼굴 모델만 vs 얼굴+어깨 (어깨가 보이는 프레임)", "", *head]
    L.append(row("얼굴 모델만", res["face_only_on_shoulder_frames"]))
    L.append(row("얼굴+어깨 모델", res["face_shoulder_on_shoulder_frames"]))
    L += ["", "## 노트북별 (전체 참가자로 한 명씩 빼고 시험)", "", *head]
    L.append(row(f"김도형 맥 ({int(mac.sum()):,}프레임)", res["device"]["mac"]))
    L.append(row("이동규 노트북 (P12~P19)", res["device"]["laptop"]))
    L.append("")
    REPORT.write_text("\n".join(L), encoding="utf-8")
    print(f"[extra] {REPORT}")


if __name__ == "__main__":
    main()
