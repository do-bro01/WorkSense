"""자세 모델 학습·평가 (설계 2026-11-13 5장).

    uv sync --group posture --group train
    uv run --group posture --group train python -m posture.train              # 평가 보고서 + 최종 모델
    uv run --group posture --group train python -m posture.train --eval-only  # 평가 보고서만

data/dataset/의 수집 파일로 세 방식을 같은 프레임, 같은 분할로 비교한다.
  1. 규칙: 서버 규칙 (head_top_ratio > 1.15 또는 pitch > 20°). 나쁨/안 나쁨만 판정
  2. 로지스틱 회귀: 사람이 고른 기준 대비 특징값만 (얼굴 3개, 어깨가 보이면 6개)
  3. 신경망: MediaPipe 점 좌표 입력 (posture/model_input.py)
분할은 참가자 한 명씩 빼고 학습해 그 사람으로 시험한다. 같은 사람 데이터가 학습과 시험에 섞이지 않는다.

결과
  docs/specs/자세모델_평가.md                 보고서
  posture/model/posture_face.onnx            얼굴 모델 (전체 참가자로 다시 학습)
  posture/model/posture_face_shoulder.onnx   얼굴+어깨 모델
  posture/model/meta.json                    클래스, 입력 버전·길이, 평가 요약
실행 쪽(posture/classifier.py)은 onnxruntime만 쓴다. torch는 학습에만 필요하다.
"""

import argparse
import json
import random
import warnings
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import yaml
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

from posture.augment import AugmentConfig, augment_batch
from posture.dataset import (
    DATASET_DIR,
    Segment,
    read_dataset,
    record_features,
    record_landmarks,
)
from posture.download_models import ROOT
from posture.features import baseline_from, to_relative
from posture.model_input import (
    FACE_INPUT_LEN,
    INPUT_VERSION,
    SHOULDER_INPUT_LEN,
    face_input,
    shoulder_input,
)
from posture.poses import BAD_CLASSES, CLASSES

MODEL_DIR = Path(__file__).parent / "model"
REPORT = ROOT / "docs" / "specs" / "자세모델_평가.md"
POSTURE_YAML = ROOT / "backend" / "config" / "posture.yaml"
FACE_REL = ("face_scale_ratio", "head_top_ratio", "head_pitch_delta_deg")
SHOULDER_REL = FACE_REL + ("neck_ratio", "shoulder_height_ratio", "shoulder_tilt_delta_deg")
BAD_IDX = [CLASSES.index(c) for c in BAD_CLASSES]
LOOK_DOWN = CLASSES.index("looking_down")
EPOCHS = 60
PATIENCE = 8
WINDOW_SEC = 5.0  # 묶음 판정: 같은 구간의 이 시간 안 프레임 확률을 평균해 한 번 판정한다 (서비스는 30초 이어져야 경고)
MIN_SHOULDER_FRAMES = 20  # 어깨 프레임이 이보다 적으면 얼굴+어깨 모델을 만들지 않고 얼굴 모델을 쓴다
METHOD_LABELS = {"rule": "규칙 (이마 높이·고개 각도)", "lr": "로지스틱 회귀 (특징값 3~6개)", "mlp": "신경망 (점 좌표)"}
FRAMING_LABELS = {"shoulders": "어깨 보임", "head_only": "머리만"}
CLASS_LABELS = {"good": "바른 자세", "closer": "화면에 다가가기 (바른 자세로)", "neck_forward": "거북목 (나쁜 자세)", "looking_down": "아래 보기"}


# ---------- 데이터 ----------


@dataclass
class Frames:
    x_face: np.ndarray  # (n, FACE_INPUT_LEN)
    x_shoulder: np.ndarray  # (n, SHOULDER_INPUT_LEN). 어깨가 안 보이는 행은 0
    has_shoulder: np.ndarray  # (n,) bool
    y: np.ndarray  # (n,) CLASSES 번호
    participant: np.ndarray  # (n,) str
    framing: np.ndarray  # (n,) str
    rel: list[dict]  # 기준 대비 특징값 (규칙·로지스틱 회귀 입력)
    segment: np.ndarray = None  # (n,) int. 같은 구간 파일이면 같은 번호 (묶음 판정용)
    t: np.ndarray = None  # (n,) float. 구간 시작부터 지난 초

    def __post_init__(self):
        n = len(self.y)
        if self.segment is None:
            self.segment = np.zeros(n, dtype=np.int64)
        if self.t is None:
            self.t = np.arange(n, dtype=np.float64)

    def take(self, idx: np.ndarray) -> "Frames":
        return Frames(
            self.x_face[idx], self.x_shoulder[idx], self.has_shoulder[idx], self.y[idx],
            self.participant[idx], self.framing[idx], [self.rel[i] for i in idx],
            self.segment[idx], self.t[idx],
        )  # fmt: skip


def build_frames(segments: list[Segment]) -> Frames:
    """참가자·구도마다 baseline 구간의 중앙값을 기준값으로 삼아 입력을 만든다. baseline 구간 자체는 학습에 쓰지 않는다."""
    groups: dict[tuple[str, str], list[Segment]] = {}
    for s in segments:
        groups.setdefault((s.participant, s.framing), []).append(s)
    xf, xs, hs, ys, ps, fs, rels, sids, ts = [], [], [], [], [], [], [], [], []
    seg_id = 0
    for (participant, framing), segs in sorted(groups.items()):
        base_frames = [record_features(r) for s in segs if s.pose == "baseline" for r in s.frames]
        if not base_frames:
            print(f"[train] {participant}/{framing}: 기준 자세 구간이 없어 건너뜁니다.")
            continue
        base = baseline_from(base_frames)
        for s in segs:
            if s.pose == "baseline":
                continue
            seg_id += 1
            t0 = _seconds(s.frames[0]) if s.frames else 0.0
            for r in s.frames:
                lm, cur = record_landmarks(r), record_features(r)
                f = face_input(lm, cur, base)
                if f is None:
                    continue
                sh = shoulder_input(lm, cur, base)
                xf.append(f)
                xs.append(sh if sh is not None else np.zeros(SHOULDER_INPUT_LEN, dtype=np.float32))
                hs.append(sh is not None)
                ys.append(CLASSES.index(s.pose))
                ps.append(participant)
                fs.append(framing)
                rels.append(to_relative(cur, base))
                sids.append(seg_id)
                ts.append(_seconds(r) - t0)
    n = len(ys)
    return Frames(
        np.asarray(xf, dtype=np.float32).reshape(n, FACE_INPUT_LEN),
        np.asarray(xs, dtype=np.float32).reshape(n, SHOULDER_INPUT_LEN),
        np.asarray(hs, dtype=bool),
        np.asarray(ys, dtype=np.int64),
        np.asarray(ps, dtype=object),
        np.asarray(fs, dtype=object),
        rels,
        np.asarray(sids, dtype=np.int64),
        np.asarray(ts, dtype=np.float64),
    )


def _seconds(record: dict) -> float:
    t = record.get("t")
    try:
        return datetime.fromisoformat(t).timestamp()
    except (TypeError, ValueError):
        return 0.0


# ---------- 규칙 ----------


def _rule_limits() -> tuple[float, float]:
    rule = yaml.safe_load(POSTURE_YAML.read_text(encoding="utf-8"))["classification"]["rule"]
    return rule["head_top_ratio_max"], rule["head_pitch_delta_deg_max"]


_LIMITS = _rule_limits()


def rule_is_bad(rel: dict) -> bool:
    top, pitch = _LIMITS
    return rel["head_top_ratio"] > top or rel["head_pitch_delta_deg"] > pitch


# ---------- 신경망 ----------


@dataclass(frozen=True)
class TrainConfig:
    """신경망 학습 설정. 수업에서 비교한 것들(최적화 함수, 드롭아웃, 배치 정규화, 데이터 증강)을 바꿔 볼 수 있다."""

    optimizer: str = "adamw"  # sgd | momentum | adam | adamw
    lr: float = 1e-3
    weight_decay: float = 1e-4
    hidden: tuple[int, ...] = (64, 32)
    dropout: float = 0.2
    batchnorm: bool = False
    augment: AugmentConfig = field(default_factory=AugmentConfig)
    batch_size: int = 256

    def describe(self) -> str:
        opt = {"sgd": "SGD", "momentum": "SGD+Momentum", "adam": "Adam", "adamw": "AdamW"}[self.optimizer]
        layers = "-".join(str(h) for h in self.hidden)
        return f"{opt} lr {self.lr:g}, 은닉층 {layers}, 드롭아웃 {self.dropout:g}, 배치 정규화 {'켬' if self.batchnorm else '끔'}, 증강 {self.augment.name}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["hidden"] = list(self.hidden)
        return d


DEFAULT_CONFIG = TrainConfig()


def config_from_dict(d: dict) -> TrainConfig:
    d = dict(d)
    d["hidden"] = tuple(d.get("hidden", DEFAULT_CONFIG.hidden))
    d["augment"] = AugmentConfig(**d.get("augment", {}))
    return TrainConfig(**d)


def load_config(path: Path) -> TrainConfig:
    """설정 JSON을 읽는다. tune의 results.json이면 "chosen"을 쓴다."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return config_from_dict(d.get("chosen", d))


class MLP(nn.Module):
    """입력 → 은닉층들 → 4. 입력 표준화(평균·표준편차)를 버퍼로 들고 있어 ONNX에 함께 들어간다."""

    def __init__(
        self, n_in: int, mean: np.ndarray, std: np.ndarray, n_out: int = len(CLASSES),
        hidden: tuple[int, ...] = (64, 32), dropout: float = 0.2, batchnorm: bool = False,
    ):  # fmt: skip
        super().__init__()
        self.register_buffer("mean", torch.as_tensor(mean, dtype=torch.float32))
        self.register_buffer("std", torch.as_tensor(std, dtype=torch.float32))
        layers: list[nn.Module] = []
        prev = n_in
        for h in hidden:
            layers.append(nn.Linear(prev, h))
            if batchnorm:
                layers.append(nn.BatchNorm1d(h))
            layers.append(nn.ReLU())
            if dropout > 0:
                layers.append(nn.Dropout(dropout))
            prev = h
        layers.append(nn.Linear(prev, n_out))
        self.net = nn.Sequential(*layers)
        self.best_epoch = 0
        self.history: list[dict] = []

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net((x - self.mean) / self.std)


class _Probs(nn.Module):
    def __init__(self, model: MLP):
        super().__init__()
        self.model = model

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return torch.softmax(self.model(x), dim=1)


def _seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def _optimizer(cfg: TrainConfig, params) -> torch.optim.Optimizer:
    if cfg.optimizer == "sgd":
        return torch.optim.SGD(params, lr=cfg.lr, weight_decay=cfg.weight_decay)
    if cfg.optimizer == "momentum":
        return torch.optim.SGD(params, lr=cfg.lr, momentum=0.9, weight_decay=cfg.weight_decay)
    if cfg.optimizer == "adam":
        return torch.optim.Adam(params, lr=cfg.lr, weight_decay=cfg.weight_decay)
    if cfg.optimizer == "adamw":
        return torch.optim.AdamW(params, lr=cfg.lr, weight_decay=cfg.weight_decay)
    raise ValueError(f"모르는 최적화 함수: {cfg.optimizer}")


def _loss_acc(model: MLP, loss_fn, x: torch.Tensor, y: torch.Tensor) -> tuple[float, float]:
    model.eval()
    with torch.no_grad():
        out = model(x)
        return loss_fn(out, y).item(), (out.argmax(1) == y).float().mean().item()


def train_mlp(
    x: np.ndarray, y: np.ndarray, val: tuple[np.ndarray, np.ndarray] | None = None, seed: int = 0,
    epochs: int = EPOCHS, cfg: TrainConfig = DEFAULT_CONFIG, history: bool = False, patience: int | None = PATIENCE,
) -> MLP:  # fmt: skip
    """클래스 가중 교차 엔트로피. val이 있으면 검증 손실로 조기 종료하고 가장 좋았던 가중치로 돌린다.

    history=True면 epoch마다 학습·검증 손실과 정확도를 model.history에 남긴다 (학습 곡선).
    """
    _seed(seed)
    rng = np.random.default_rng(seed)
    std = x.std(axis=0)
    model = MLP(x.shape[1], x.mean(axis=0), np.where(std < 1e-6, 1.0, std), hidden=cfg.hidden, dropout=cfg.dropout, batchnorm=cfg.batchnorm)
    counts = np.bincount(y, minlength=len(CLASSES)).astype(np.float32)
    weight = np.where(counts > 0, len(y) / (len(CLASSES) * np.maximum(counts, 1)), 0.0)
    loss_fn = nn.CrossEntropyLoss(weight=torch.as_tensor(weight, dtype=torch.float32))
    opt = _optimizer(cfg, model.parameters())
    xt, yt = torch.as_tensor(x), torch.as_tensor(y)
    vx, vy = (torch.as_tensor(val[0]), torch.as_tensor(val[1])) if val is not None else (None, None)
    best, best_state, wait = float("inf"), None, 0
    for epoch in range(epochs):
        model.train()
        order = torch.randperm(len(yt))
        for i in range(0, len(order), cfg.batch_size):
            b = order[i : i + cfg.batch_size]
            if len(b) < 2 and cfg.batchnorm:
                continue  # 배치 정규화는 1개짜리 배치를 못 받는다
            xb = xt[b]
            if cfg.augment.enabled:
                xb = torch.as_tensor(augment_batch(xb.numpy(), rng, cfg.augment))
            opt.zero_grad()
            loss_fn(model(xb), yt[b]).backward()
            opt.step()
        if history:
            tl, ta = _loss_acc(model, loss_fn, xt, yt)
            row = {"epoch": epoch + 1, "train_loss": tl, "train_acc": ta}
            if vx is not None:
                row["val_loss"], row["val_acc"] = _loss_acc(model, loss_fn, vx, vy)
            model.history.append(row)
        if val is not None:
            v = row["val_loss"] if history else _loss_acc(model, loss_fn, vx, vy)[0]
            if v < best - 1e-4:
                best, wait, model.best_epoch = v, 0, epoch + 1
                best_state = {k: t.clone() for k, t in model.state_dict().items()}
            else:
                wait += 1
                if patience is not None and wait >= patience:
                    break
    if best_state is not None:
        model.load_state_dict(best_state)
    else:
        model.best_epoch = epochs
    model.eval()
    return model


def predict_proba(model: MLP, x: np.ndarray) -> np.ndarray:
    with torch.no_grad():
        return torch.softmax(model(torch.as_tensor(x)), dim=1).numpy()


# ---------- 로지스틱 회귀 ----------


def _rel_matrix(rels: list[dict], keys: tuple[str, ...]) -> np.ndarray:
    return np.asarray([[r[k] for k in keys] for r in rels], dtype=np.float64).reshape(len(rels), len(keys))


def _train_lr(x: np.ndarray, y: np.ndarray):
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced"))
    model.fit(x, y)
    return model


def _lr_proba(model, x: np.ndarray) -> np.ndarray:
    """학습에 없던 클래스 칸은 0으로 채워 5칸을 맞춘다."""
    out = np.zeros((len(x), len(CLASSES)))
    out[:, model.classes_] = model.predict_proba(x)
    return out


# ---------- 평가 ----------


def _two_models(train: Frames, test: Frames, fit, proba, x_face, x_shoulder) -> np.ndarray:
    """얼굴 모델은 모든 프레임으로, 얼굴+어깨 모델은 어깨가 보이는 프레임으로 학습하고, 프레임마다 맞는 모델로 예측한다."""
    face = fit(x_face(train), train.y)
    pred = proba(face, x_face(test))
    sh = train.has_shoulder
    if sh.sum() >= MIN_SHOULDER_FRAMES and len(set(train.y[sh].tolist())) >= 2 and test.has_shoulder.any():
        model = fit(x_shoulder(train.take(np.flatnonzero(sh))), train.y[sh])
        idx = np.flatnonzero(test.has_shoulder)
        pred[idx] = proba(model, x_shoulder(test.take(idx)))
    return pred


def _metrics(y: np.ndarray, pred5: np.ndarray | None, bad_pred: np.ndarray) -> dict:
    bad_true = np.isin(y, BAD_IDX)
    look = y == LOOK_DOWN
    return {
        "frames": int(len(y)),
        "accuracy": float((pred5 == y).mean()) if pred5 is not None and len(y) else None,
        "macro_f1": float(f1_score(y, pred5, labels=range(len(CLASSES)), average="macro", zero_division=0)) if pred5 is not None and len(y) else None,
        "bad_f1": float(f1_score(bad_true, bad_pred, zero_division=0)) if len(y) else None,
        "looking_down_false_alarm": float(bad_pred[look].mean()) if look.any() else None,
    }


def window_votes(frames: Frames, probs: np.ndarray, window_sec: float = WINDOW_SEC) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """같은 구간 안에서 window_sec마다 확률을 평균해 한 번씩 판정한다. (정답, 예측, 묶음 번호별 참가자)를 돌려준다."""
    keys = frames.segment.astype(np.int64) * 100000 + np.floor(frames.t / window_sec).astype(np.int64)
    uniq, inv = np.unique(keys, return_inverse=True)
    summed = np.zeros((len(uniq), probs.shape[1]))
    np.add.at(summed, inv, probs)
    first = np.zeros(len(uniq), dtype=np.int64)
    first[inv[::-1]] = np.arange(len(inv))[::-1]
    return frames.y[first], summed.argmax(1), frames.participant[first]


def predict_split(train: Frames, test: Frames, cfg: TrainConfig = DEFAULT_CONFIG, seed: int = 0, epochs: int = EPOCHS,
                  val: Frames | None = None, methods: tuple[str, ...] = ("lr", "mlp"), best_epochs: list | None = None) -> dict[str, np.ndarray]:
    """train으로 학습해 test의 클래스 확률을 낸다. val이 있으면 신경망 조기 종료에 쓴다."""

    def fit_mlp(x, y):
        v = None
        if val is not None:
            if x.shape[1] == FACE_INPUT_LEN:
                v = (val.x_face, val.y)
            elif val.has_shoulder.any():
                v = (val.x_shoulder[val.has_shoulder], val.y[val.has_shoulder])
        m = train_mlp(x, y, v, seed, epochs, cfg)
        if best_epochs is not None:
            best_epochs.append(m.best_epoch)
        return m

    out = {}
    if "mlp" in methods:
        out["mlp"] = _two_models(train, test, fit_mlp, predict_proba, lambda f: f.x_face, lambda f: f.x_shoulder)
    if "lr" in methods:
        out["lr"] = _two_models(train, test, _train_lr, _lr_proba, lambda f: _rel_matrix(f.rel, FACE_REL), lambda f: _rel_matrix(f.rel, SHOULDER_REL))
    return out


def loso_probs(frames: Frames, cfg: TrainConfig = DEFAULT_CONFIG, seed: int = 0, epochs: int = EPOCHS,
               methods: tuple[str, ...] = ("lr", "mlp"), best_epochs: list | None = None) -> dict[str, np.ndarray]:
    """참가자 한 명씩 빼고 학습해 그 사람의 확률을 채운다. 빠진 사람 다음 순서 한 명은 조기 종료용 검증에 쓴다."""
    people = sorted(set(frames.participant.tolist()))
    probs = {m: np.zeros((len(frames.y), len(CLASSES))) for m in methods}
    for held in people:
        test_idx = np.flatnonzero(frames.participant == held)
        others = [p for p in people if p != held]
        val_p = others[0] if len(others) >= 3 else None
        train_idx = np.flatnonzero((frames.participant != held) & (frames.participant != val_p))
        val = frames.take(np.flatnonzero(frames.participant == val_p)) if val_p else None
        got = predict_split(frames.take(train_idx), frames.take(test_idx), cfg, seed, epochs, val, methods, best_epochs)
        for m in methods:
            probs[m][test_idx] = got[m]
    return probs


def summarize(frames: Frames, probs: dict[str, np.ndarray], window_sec: float = WINDOW_SEC) -> dict:
    """확률 → 프레임 단위 지표와 묶음 판정 지표."""
    out = {}
    for m, pr in probs.items():
        pred = pr.argmax(1)
        wy, wp, _ = window_votes(frames, pr, window_sec)
        out[m] = {
            "frame": _metrics(frames.y, pred, np.isin(pred, BAD_IDX)),
            "window": _metrics(wy, wp, np.isin(wp, BAD_IDX)),
        }
    return out


def evaluate_loso(frames: Frames, seed: int = 0, epochs: int = EPOCHS, cfg: TrainConfig = DEFAULT_CONFIG) -> dict:
    people = sorted(set(frames.participant.tolist()))
    base = {"participants": len(people), "frames": int(len(frames.y)), "date": datetime.now(timezone.utc).date().isoformat(), "config": cfg.describe()}
    if len(people) < 2:
        return {**base, "skipped": "참가자 부족"}

    best_epochs: list[int] = []
    probs = loso_probs(frames, cfg, seed, epochs, best_epochs=best_epochs)
    p5 = {m: pr.argmax(1) for m, pr in probs.items()}
    rule = np.asarray([rule_is_bad(r) for r in frames.rel], dtype=bool)
    folds = []
    for held in people:
        idx = frames.participant == held
        folds.append({
            "participant": held,
            "frames": int(idx.sum()),
            "mlp_accuracy": float((p5["mlp"][idx] == frames.y[idx]).mean()),
            "lr_accuracy": float((p5["lr"][idx] == frames.y[idx]).mean()),
        })  # fmt: skip
    folds.sort(key=lambda f: int(f["participant"][1:]) if f["participant"][1:].isdigit() else 0)

    def method_metrics(mask: np.ndarray) -> dict:
        y = frames.y[mask]
        return {
            "rule": _metrics(y, None, rule[mask]),
            "lr": _metrics(y, p5["lr"][mask], np.isin(p5["lr"][mask], BAD_IDX)),
            "mlp": _metrics(y, p5["mlp"][mask], np.isin(p5["mlp"][mask], BAD_IDX)),
        }

    everything = np.ones(len(frames.y), dtype=bool)
    windows = {m: v["window"] for m, v in summarize(frames, probs).items()}
    return {
        **base,
        "by_method": method_metrics(everything),
        "by_method_window": windows,
        "by_framing": {f: method_metrics(frames.framing == f) for f in ("shoulders", "head_only") if (frames.framing == f).any()},
        "confusion": confusion_matrix(frames.y, p5["mlp"], labels=range(len(CLASSES))).tolist(),
        "folds": folds,
        "best_epoch": int(np.median(best_epochs)) if best_epochs else epochs,
    }


# ---------- 보고서 ----------


def _pct(v: float | None) -> str:
    return "-" if v is None else f"{v * 100:.1f}%"


def write_report(res: dict, path: Path) -> None:
    lines = [
        "# 자세 모델 평가",
        "",
        f"- 만든 날: {res.get('date', datetime.now(timezone.utc).date().isoformat())} (`python -m posture.train`이 만든 문서)",
        f"- 참가자 {res['participants']}명, 프레임 {res['frames']:,}개 (기준 자세 구간 제외)",
        "- 분할: 참가자 한 명씩 빼고 나머지로 학습해 그 사람으로 시험 (처음 보는 사람에 대한 성능)",
        "- 나쁜 자세 = 거북목 (목·상체가 화면 쪽으로 나온 것 전체. 정면 카메라로는 상체 숙이기와 구별되지 않아 합쳤다). 아래 보기(필기)는 바로 경고할 자세가 아니다",
        *([f"- 신경망 학습 설정: {res['config']}"] if res.get("config") else []),
        "",
    ]
    if res.get("skipped"):
        lines += [f"**평가를 건너뛰었습니다: {res['skipped']}** (2명 이상 필요)", ""]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        return

    def table(by: dict) -> list[str]:
        out = ["| 방식 | 4가지 정확도 | 4가지 macro-F1 | 나쁜 자세 F1 | 아래 보기를 나쁜 자세로 잘못 잡은 비율 |", "| --- | --- | --- | --- | --- |"]
        for k in ("rule", "lr", "mlp"):
            m = by[k]
            out.append(f"| {METHOD_LABELS[k]} | {_pct(m['accuracy'])} | {_pct(m['macro_f1'])} | {_pct(m['bad_f1'])} | {_pct(m['looking_down_false_alarm'])} |")
        return out

    lines += ["## 종합", ""] + table(res["by_method"]) + [""]
    lines += ["규칙은 나쁨/안 나쁨만 판정하므로 4가지 정확도가 없다.", ""]
    if res.get("by_method_window"):
        lines += [
            f"## {WINDOW_SEC:g}초 묶음 판정",
            "",
            f"같은 구간 안에서 {WINDOW_SEC:g}초마다 프레임 확률을 평균해 한 번 판정한다. 서비스는 나쁜 자세가 30초 이어져야 경고하므로 프레임 한 장보다 실제 경험에 가깝다.",
            "",
            "| 방식 | 묶음 수 | 4가지 정확도 | 4가지 macro-F1 | 나쁜 자세 F1 | 아래 보기를 나쁜 자세로 잘못 잡은 비율 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for k in ("lr", "mlp"):
            m = res["by_method_window"][k]
            lines.append(f"| {METHOD_LABELS[k]} | {m['frames']:,} | {_pct(m['accuracy'])} | {_pct(m['macro_f1'])} | {_pct(m['bad_f1'])} | {_pct(m['looking_down_false_alarm'])} |")
        lines.append("")
    for f, by in res["by_framing"].items():
        lines += [f"## 구도별: {FRAMING_LABELS[f]} ({by['mlp']['frames']:,}프레임)", ""] + table(by) + [""]
    lines += ["## 신경망 혼동 행렬 (행: 실제, 열: 예측)", ""]
    names = [CLASS_LABELS[c] for c in CLASSES]
    lines += ["| 실제 \\ 예측 | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
    for name, row in zip(names, res["confusion"]):
        lines.append(f"| {name} | " + " | ".join(str(v) for v in row) + " |")
    lines += ["", "## 참가자별 (그 사람을 처음 보는 모델로 시험)", "", "| 참가자 | 프레임 | 로지스틱 회귀 | 신경망 |", "| --- | --- | --- | --- |"]
    for fold in res["folds"]:
        lines.append(f"| {fold['participant']} | {fold['frames']:,} | {_pct(fold['lr_accuracy'])} | {_pct(fold['mlp_accuracy'])} |")
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------- 내보내기 ----------


def export_onnx(model: MLP, path: Path, input_len: int) -> None:
    """확률(softmax)까지 포함해 내보낸다. 실행 쪽은 원본 입력 벡터만 넣으면 된다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    wrapped = _Probs(model).eval()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(
            wrapped,
            (torch.zeros(1, input_len),),
            str(path),
            input_names=["x"],
            output_names=["probs"],
            dynamic_axes={"x": {0: "n"}, "probs": {0: "n"}},
            dynamo=False,
        )


def check_parity(model: MLP, path: Path, input_len: int) -> float:
    """같은 입력에 대한 PyTorch와 onnxruntime 확률의 최대 차이. 1e-4보다 크면 예외."""
    import onnxruntime as ort

    x = np.random.default_rng(0).normal(size=(32, input_len)).astype(np.float32)
    ref = predict_proba(model, x)
    got = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"]).run(None, {"x": x})[0]
    diff = float(np.abs(ref - got).max())
    if diff > 1e-4:
        raise RuntimeError(f"ONNX 결과가 PyTorch와 다릅니다 (최대 차이 {diff})")
    return diff


def run(data: Path, out: Path, report: Path, epochs: int = EPOCHS, eval_only: bool = False, cfg: TrainConfig = DEFAULT_CONFIG) -> dict:
    segments = read_dataset(data)
    frames = build_frames(segments)
    people = sorted(set(frames.participant.tolist()))
    counts = Counter(CLASSES[i] for i in frames.y.tolist())
    print(f"[train] 참가자 {len(people)}명, 프레임 {len(frames.y)}개: " + ", ".join(f"{CLASS_LABELS[c]} {counts.get(c, 0)}" for c in CLASSES))
    res = evaluate_loso(frames, epochs=epochs, cfg=cfg)
    write_report(res, report)
    print(f"[train] 보고서: {report}")
    if res.get("skipped"):
        print(f"[train] {res['skipped']}: 교차 검증을 건너뛰었습니다.")
    else:
        for k in ("rule", "lr", "mlp"):
            m = res["by_method"][k]
            print(f"[train] {METHOD_LABELS[k]}: 4가지 {_pct(m['accuracy'])}, 나쁜 자세 F1 {_pct(m['bad_f1'])}, 아래 보기 오경보 {_pct(m['looking_down_false_alarm'])}")
    if eval_only or len(frames.y) == 0:
        return res

    # 최종 모델: 전체 참가자로, 교차 검증에서 가장 좋았던 epoch 수(중앙값)만큼 학습한다
    final_epochs = res.get("best_epoch", epochs)
    face = train_mlp(frames.x_face, frames.y, epochs=final_epochs, cfg=cfg)
    export_onnx(face, out / "posture_face.onnx", FACE_INPUT_LEN)
    check_parity(face, out / "posture_face.onnx", FACE_INPUT_LEN)
    sh = frames.has_shoulder
    shoulder_ok = sh.sum() >= MIN_SHOULDER_FRAMES
    if shoulder_ok:
        shoulder = train_mlp(frames.x_shoulder[sh], frames.y[sh], epochs=final_epochs, cfg=cfg)
        export_onnx(shoulder, out / "posture_face_shoulder.onnx", SHOULDER_INPUT_LEN)
        check_parity(shoulder, out / "posture_face_shoulder.onnx", SHOULDER_INPUT_LEN)
    else:
        (out / "posture_face_shoulder.onnx").unlink(missing_ok=True)
    summary = {k: res["by_method"][k] for k in ("rule", "lr", "mlp")} if not res.get("skipped") else {}
    meta = {
        "input_version": INPUT_VERSION,
        "classes": list(CLASSES),
        "inputs": {"face": FACE_INPUT_LEN, **({"face_shoulder": SHOULDER_INPUT_LEN} if shoulder_ok else {})},
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "participants": len(people),
        "frames": int(len(frames.y)),
        "epochs": final_epochs,
        "config": cfg.to_dict(),
        "summary": summary,
        "summary_window": res.get("by_method_window", {}),
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[train] 모델 저장: {out}")
    return res


def main() -> None:
    parser = argparse.ArgumentParser(description="자세 모델 학습·평가")
    parser.add_argument("--data", type=Path, default=DATASET_DIR, help="수집 데이터 폴더")
    parser.add_argument("--out", type=Path, default=MODEL_DIR, help="모델을 저장할 폴더")
    parser.add_argument("--report", type=Path, default=REPORT, help="평가 보고서 경로")
    parser.add_argument("--epochs", type=int, default=EPOCHS, help="최대 epoch")
    parser.add_argument("--eval-only", action="store_true", help="평가 보고서만 만들고 모델은 저장하지 않음")
    parser.add_argument("--config", type=Path, default=None, help="학습 설정 JSON (python -m posture.tune이 만든 results.json의 chosen)")
    args = parser.parse_args()
    cfg = load_config(args.config) if args.config else DEFAULT_CONFIG
    print(f"[train] 학습 설정: {cfg.describe()}")
    run(args.data, args.out, args.report, args.epochs, args.eval_only, cfg)


if __name__ == "__main__":
    main()
