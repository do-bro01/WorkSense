"""학습·평가 스크립트 (설계 5장). 합성 데이터로 끝까지 돌아가는지 확인한다."""

import json

import pytest

np = pytest.importorskip("numpy")
torch = pytest.importorskip("torch")
pytest.importorskip("onnxruntime")
pytest.importorskip("sklearn")

from posture.dataset import read_dataset, record_landmarks  # noqa: E402
from posture.model_input import FACE_INPUT_LEN, SHOULDER_INPUT_LEN  # noqa: E402
from posture.poses import CLASSES  # noqa: E402
from posture.tests.synth import make_dataset  # noqa: E402
from posture.augment import AugmentConfig  # noqa: E402
from posture.train import (  # noqa: E402
    Frames,
    TrainConfig,
    build_frames,
    config_from_dict,
    load_config,
    check_parity,
    evaluate_loso,
    export_onnx,
    rule_is_bad,
    run,
    train_mlp,
    window_votes,
    write_report,
)


@pytest.fixture(scope="module")
def synth_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("dataset")
    make_dataset(root, participants=4, frames_per_segment=40, seed=0)
    return root


@pytest.fixture(scope="module")
def frames(synth_root):
    return build_frames(read_dataset(synth_root))


def test_record_landmarks_roundtrip(synth_root):
    seg = read_dataset(synth_root)[0]
    lm = record_landmarks(seg.frames[0])
    assert lm.image_width == 640 and len(lm.face_mesh) == 478
    assert lm.forehead.y == pytest.approx(seg.frames[0]["face"][10][1] * 480, abs=0.1)


def test_build_frames_excludes_baseline_and_labels(frames):
    # 4명 × 구도 2 × 자세 4 × 40프레임, baseline 구간은 빠진다
    assert len(frames.y) == 4 * 2 * 4 * 40
    assert set(frames.y.tolist()) == set(range(len(CLASSES)))
    assert frames.x_face.shape == (len(frames.y), FACE_INPUT_LEN)
    assert frames.x_shoulder.shape == (len(frames.y), SHOULDER_INPUT_LEN)
    # head_only 구도는 어깨가 안 보인다
    assert not frames.has_shoulder[frames.framing == "head_only"].any()
    assert frames.has_shoulder[frames.framing == "shoulders"].all()


def test_rule_is_bad_thresholds():
    assert rule_is_bad({"head_top_ratio": 1.16, "head_pitch_delta_deg": 0})
    assert not rule_is_bad({"head_top_ratio": 1.14, "head_pitch_delta_deg": 19})
    assert rule_is_bad({"head_top_ratio": 1.0, "head_pitch_delta_deg": 21})


def test_loso_runs_on_synth(frames):
    res = evaluate_loso(frames, epochs=40)
    assert res["participants"] == 4
    assert len(res["folds"]) == 4
    assert res["by_method"]["mlp"]["accuracy"] > 0.8
    assert set(res["by_method"]) == {"rule", "lr", "mlp"}
    assert res["by_method"]["rule"]["accuracy"] is None  # 규칙은 4분류를 하지 않는다
    assert 0 <= res["by_method"]["rule"]["looking_down_false_alarm"] <= 1
    assert set(res["by_framing"]) == {"shoulders", "head_only"}
    assert np.asarray(res["confusion"]).shape == (4, 4)


def test_two_participants_uses_fixed_epochs(tmp_path):
    make_dataset(tmp_path, participants=2, frames_per_segment=10, seed=1)
    res = evaluate_loso(build_frames(read_dataset(tmp_path)), epochs=5)
    assert res["participants"] == 2 and len(res["folds"]) == 2


def test_one_participant_skips_cv(tmp_path):
    make_dataset(tmp_path, participants=1, frames_per_segment=5, seed=2)
    res = evaluate_loso(build_frames(read_dataset(tmp_path)), epochs=3)
    assert res["skipped"] == "참가자 부족"


def test_export_and_parity(frames, tmp_path):
    model = train_mlp(frames.x_face, frames.y, epochs=5)
    path = tmp_path / "posture_face.onnx"
    export_onnx(model, path, FACE_INPUT_LEN)
    assert path.exists()
    assert check_parity(model, path, FACE_INPUT_LEN) <= 1e-4


def test_run_writes_models_meta_and_report(synth_root, tmp_path):
    out, report = tmp_path / "model", tmp_path / "report.md"
    run(synth_root, out, report, epochs=10)
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    assert meta["input_version"] == 1
    assert meta["classes"] == list(CLASSES)
    assert meta["inputs"] == {"face": FACE_INPUT_LEN, "face_shoulder": SHOULDER_INPUT_LEN}
    assert meta["participants"] == 4
    assert (out / "posture_face.onnx").exists() and (out / "posture_face_shoulder.onnx").exists()
    text = report.read_text(encoding="utf-8")
    assert "규칙" in text and "로지스틱 회귀" in text and "신경망" in text


def test_write_report_skipped(tmp_path):
    write_report({"skipped": "참가자 부족", "participants": 1, "frames": 50}, tmp_path / "r.md")
    assert "참가자 부족" in (tmp_path / "r.md").read_text(encoding="utf-8")


def test_build_frames_keeps_segment_and_time(frames):
    assert frames.segment.shape == frames.y.shape and frames.t.shape == frames.y.shape
    for sid in np.unique(frames.segment):
        idx = frames.segment == sid
        assert len(set(frames.y[idx].tolist())) == 1  # 한 구간은 한 자세
        assert frames.t[idx].min() >= 0


def test_window_votes_averages_probabilities_within_segment_window():
    n = 6
    fr = Frames(
        np.zeros((n, FACE_INPUT_LEN), np.float32), np.zeros((n, SHOULDER_INPUT_LEN), np.float32), np.zeros(n, bool),
        np.array([0, 0, 0, 0, 2, 2]), np.array(["P1"] * n, dtype=object), np.array(["shoulders"] * n, dtype=object), [{}] * n,
        np.array([1, 1, 1, 1, 2, 2]), np.array([0.0, 1.0, 2.0, 6.0, 0.0, 1.0]),
    )  # fmt: skip
    probs = np.zeros((n, 4))
    probs[[0, 1], 0] = 0.9  # 앞 묶음 3프레임 중 2개가 바른 자세
    probs[2, 2] = 1.0
    probs[3, 2] = 1.0  # 6초 → 다음 묶음
    probs[[4, 5], 2] = 1.0
    y, pred, who = window_votes(fr, probs, window_sec=5.0)
    assert len(y) == 3
    assert sorted(zip(y.tolist(), pred.tolist())) == [(0, 0), (0, 2), (2, 2)]
    assert set(who.tolist()) == {"P1"}


@pytest.mark.parametrize("opt", ["sgd", "momentum", "adam", "adamw"])
def test_optimizers_train(frames, opt):
    cfg = TrainConfig(optimizer=opt, lr=0.05 if opt in ("sgd", "momentum") else 1e-3)
    model = train_mlp(frames.x_face, frames.y, epochs=15, cfg=cfg)
    acc = (model(torch.as_tensor(frames.x_face)).argmax(1).numpy() == frames.y).mean()
    assert acc > 0.5


def test_history_and_batchnorm_export(frames, tmp_path):
    cfg = TrainConfig(hidden=(32, 16), dropout=0.0, batchnorm=True, augment=AugmentConfig(rotate_deg=5, ratio_sd=0.03, point_sd=0.005))
    model = train_mlp(frames.x_face, frames.y, val=(frames.x_face, frames.y), epochs=6, cfg=cfg, history=True)
    assert 1 <= len(model.history) <= 6
    assert {"epoch", "train_loss", "train_acc", "val_loss", "val_acc"} <= set(model.history[0])
    path = tmp_path / "bn.onnx"
    export_onnx(model, path, FACE_INPUT_LEN)
    assert check_parity(model, path, FACE_INPUT_LEN) <= 1e-4


def test_config_describe():
    assert "AdamW" in TrainConfig().describe()
    assert "배치 정규화 켬" in TrainConfig(batchnorm=True).describe()


def test_config_roundtrip_and_load_tune_results(tmp_path):
    cfg = TrainConfig(optimizer="momentum", lr=0.01, hidden=(128, 64), dropout=0.5, batchnorm=True, augment=AugmentConfig(rotate_deg=10, point_sd=0.01))
    assert config_from_dict(cfg.to_dict()) == cfg
    path = tmp_path / "results.json"
    path.write_text(json.dumps({"chosen": cfg.to_dict(), "other": 1}), encoding="utf-8")
    assert load_config(path) == cfg
