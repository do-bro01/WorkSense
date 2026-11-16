"""학습한 모델로 자세 분류 (설계 4.5). 모델 파일이 없거나 맞지 않으면 None을 돌려 규칙 판정으로 동작한다."""

import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("onnxruntime")

from posture.classifier import PostureClassifier  # noqa: E402
from posture.features import compute_features  # noqa: E402
from posture.model_input import FACE_INPUT_LEN, INPUT_VERSION, SHOULDER_INPUT_LEN  # noqa: E402
from posture.poses import CLASSES  # noqa: E402
from posture.tests.test_features import Point  # noqa: E402
from posture.tests.test_model_input import BASE, lm_with  # noqa: E402


def write_meta(d, **over):
    meta = {
        "input_version": INPUT_VERSION,
        "classes": list(CLASSES),
        "inputs": {"face": FACE_INPUT_LEN, "face_shoulder": SHOULDER_INPUT_LEN},
    } | over
    d.mkdir(parents=True, exist_ok=True)
    (d / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_load_missing_dir_returns_none(tmp_path, capsys):
    assert PostureClassifier.load(tmp_path / "none") is None


def test_load_version_mismatch_returns_none(tmp_path, capsys):
    write_meta(tmp_path, input_version=INPUT_VERSION + 1)
    (tmp_path / "posture_face.onnx").write_bytes(b"x")
    assert PostureClassifier.load(tmp_path) is None
    assert "입력 버전" in capsys.readouterr().out


def test_load_input_len_mismatch_returns_none(tmp_path, capsys):
    write_meta(tmp_path, inputs={"face": FACE_INPUT_LEN + 1})
    (tmp_path / "posture_face.onnx").write_bytes(b"x")
    assert PostureClassifier.load(tmp_path) is None


def test_load_partial_files_returns_none(tmp_path, capsys):
    write_meta(tmp_path)  # 두 모델이 있다고 적혀 있는데 얼굴 모델 파일만 있다
    (tmp_path / "posture_face.onnx").write_bytes(b"x")
    assert PostureClassifier.load(tmp_path) is None


def test_load_broken_onnx_returns_none(tmp_path, capsys):
    write_meta(tmp_path, inputs={"face": FACE_INPUT_LEN})
    (tmp_path / "posture_face.onnx").write_bytes(b"not an onnx file")
    assert PostureClassifier.load(tmp_path) is None


@pytest.fixture(scope="module")
def model_dir(tmp_path_factory):
    pytest.importorskip("torch")
    from posture.train import export_onnx, train_mlp

    d = tmp_path_factory.mktemp("model")
    rng = np.random.default_rng(0)
    y = np.arange(200) % len(CLASSES)
    face = train_mlp(rng.normal(size=(200, FACE_INPUT_LEN)).astype(np.float32), y, epochs=2)
    export_onnx(face, d / "posture_face.onnx", FACE_INPUT_LEN)
    write_meta(d, inputs={"face": FACE_INPUT_LEN})  # 얼굴 모델만
    return d


def test_classify_returns_probs(model_dir):
    clf = PostureClassifier.load(model_dir)
    lm = lm_with()
    name, probs = clf.classify(lm, compute_features(lm), BASE)
    assert set(probs) == set(CLASSES)
    assert sum(probs.values()) == pytest.approx(1.0, abs=1e-4)


def test_classify_uses_face_model_when_no_shoulder_model(model_dir):
    clf = PostureClassifier.load(model_dir)
    lm = lm_with()  # 어깨가 보이지만 얼굴+어깨 모델이 없다
    name, _ = clf.classify(lm, compute_features(lm), BASE)
    assert name == "face"


def test_classify_none_without_face_mesh(model_dir):
    from posture.tests.test_features import upright

    clf = PostureClassifier.load(model_dir)
    lm = upright(shoulder_a=Point(540, 500))
    assert clf.classify(lm, compute_features(lm), BASE) is None


def test_load_onnx_shape_mismatch_returns_none(tmp_path, capsys):
    """meta.json은 새것인데 ONNX는 예전 것(입력 길이가 다름)이면 규칙으로."""
    pytest.importorskip("torch")
    from posture.train import export_onnx, train_mlp

    rng = np.random.default_rng(0)
    old = train_mlp(rng.normal(size=(50, FACE_INPUT_LEN + 3)).astype(np.float32), np.arange(50) % len(CLASSES), epochs=1)
    export_onnx(old, tmp_path / "posture_face.onnx", FACE_INPUT_LEN + 3)
    write_meta(tmp_path, inputs={"face": FACE_INPUT_LEN})
    assert PostureClassifier.load(tmp_path) is None
