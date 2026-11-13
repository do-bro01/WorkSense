"""데이터 수집 파일 쓰기·읽기 (설계 4.3). 점 좌표와 라벨만 저장한다."""

from datetime import datetime, timezone

import pytest

from posture.dataset import SegmentWriter, frame_record, read_dataset, valid_participant
from posture.features import compute_features
from posture.tests.test_features import upright
from posture.tests.test_landmarks_raw import FACE_MESH, POSE_POINTS

STARTED = datetime(2026, 11, 15, 14, 15, 0, tzinfo=timezone.utc)


def record(i: int = 0) -> dict:
    lm = upright(face_mesh=FACE_MESH, pose_points=POSE_POINTS)
    return frame_record(STARTED.replace(second=i), lm, compute_features(lm))


def test_frame_record_keys_and_rounding():
    r = record()
    assert set(r) == {"t", "image", "face", "pose", "rotation", "abs_features"}
    assert r["image"] == {"w": 1280, "h": 720}
    assert len(r["face"]) == 478 and len(r["pose"]) == 33
    assert r["abs_features"]["face_scale"] == round(r["abs_features"]["face_scale"], 4)


def test_writer_roundtrip(tmp_path):
    w = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED)
    w.add(record(0))
    w.add(record(1))
    assert w.count == 2
    path = w.finish()
    assert path == tmp_path / "P1" / "shoulders" / "good-20261115T141500.jsonl.gz"
    [seg] = read_dataset(tmp_path)
    assert (seg.participant, seg.framing, seg.pose) == ("P1", "shoulders", "good")
    assert len(seg.frames) == 2
    assert seg.frames[0]["abs_features"] == record(0)["abs_features"]


def test_finish_without_frames_writes_nothing(tmp_path):
    w = SegmentWriter(tmp_path, "P1", "head_only", "slouch", STARTED)
    assert w.finish() is None
    assert not any(tmp_path.rglob("*.gz"))


def test_discard_removes_partial(tmp_path):
    w = SegmentWriter(tmp_path, "P2", "shoulders", "baseline", STARTED)
    w.add(record())
    w.discard()
    assert w.finish() is None
    assert read_dataset(tmp_path) == []


@pytest.mark.parametrize("pid", ["../x", "P1/..", "p1", "", "P", "P1234", "P1\\x"])
def test_invalid_participant_rejected(tmp_path, pid):
    assert not valid_participant(pid)
    with pytest.raises(ValueError):
        SegmentWriter(tmp_path, pid, "shoulders", "good", STARTED)


def test_valid_participants():
    assert valid_participant("P1") and valid_participant("P12") and valid_participant("P123")


def test_invalid_pose_and_framing_rejected(tmp_path):
    with pytest.raises(ValueError):
        SegmentWriter(tmp_path, "P1", "shoulders", "head_down", STARTED)
    with pytest.raises(ValueError):
        SegmentWriter(tmp_path, "P1", "side", "good", STARTED)


def test_read_dataset_skips_unknown_files(tmp_path):
    (tmp_path / "P1" / "shoulders").mkdir(parents=True)
    (tmp_path / "P1" / "shoulders" / "notes.txt").write_text("x")
    assert read_dataset(tmp_path) == []
