"""학습 실험 (posture/tune.py). 합성 데이터로 빠른 모드가 끝까지 돌아가는지 확인한다."""

import json
import sys

import pytest

pytest.importorskip("torch")
pytest.importorskip("matplotlib")

from posture import tune  # noqa: E402
from posture.dataset import read_dataset  # noqa: E402
from posture.tests.synth import make_dataset  # noqa: E402
from posture.train import build_frames  # noqa: E402


def test_people_range():
    assert tune._people_range("P1-P3,P7") == ["P1", "P2", "P3", "P7"]


def test_baseline_point_frames_keeps_shape(tmp_path):
    make_dataset(tmp_path, participants=2, frames_per_segment=8, seed=3)
    segs = read_dataset(tmp_path)
    fr = build_frames(segs)
    rel = tune.baseline_point_frames(segs, fr)
    assert rel.x_face.shape == fr.x_face.shape and rel.x_shoulder.shape == fr.x_shoulder.shape
    assert (rel.y == fr.y).all()
    assert not (rel.x_face == fr.x_face).all()


def test_quick_run_writes_report_figures_and_results(tmp_path, monkeypatch):
    data = tmp_path / "data"
    make_dataset(data, participants=4, frames_per_segment=20, seed=4)
    figs, report = tmp_path / "figs", tmp_path / "report.md"
    monkeypatch.setattr(tune, "EXPERIMENTS", tune.EXPERIMENTS[:2] + tune.EXPERIMENTS[-1:])
    argv = ["tune", "--data", str(data), "--tune", "P1-P3", "--exam", "P4", "--quick", "--fig-dir", str(figs), "--report", str(report)]
    monkeypatch.setattr(sys, "argv", argv)
    tune.main()
    res = json.loads((figs / "results.json").read_text(encoding="utf-8"))
    assert {"chosen", "experiments", "exam", "full", "input_exp", "data_size"} <= set(res)
    for name in ("compare.png", "learning_curve.png", "data_size.png", "confusion.png"):
        assert (figs / name).stat().st_size > 1000
    assert "고른 설정" in report.read_text(encoding="utf-8")
