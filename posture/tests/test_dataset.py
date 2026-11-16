"""데이터 수집 파일 쓰기·읽기 (설계 4.3). 점 좌표와 라벨만 저장한다."""

from datetime import datetime, timezone

import pytest

from posture.dataset import SegmentWriter, frame_record, participant_progress, read_dataset, valid_participant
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
    w = SegmentWriter(tmp_path, "P1", "head_only", "neck_forward", STARTED)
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


# ---------- 다시 찍기 (2026-11-16) ----------


def test_rerecord_replaces_previous_file(tmp_path):
    old = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED)
    old.add(record(0))
    old.finish()
    new = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED.replace(minute=30))
    new.add(record(0))
    new.add(record(1))
    path = new.finish()
    files = list((tmp_path / "P1" / "shoulders").glob("good-*.jsonl.gz"))
    assert files == [path]
    [seg] = read_dataset(tmp_path)
    assert len(seg.frames) == 2


def test_rerecord_keeps_other_poses_and_participants(tmp_path):
    for pid, framing, pose in [("P1", "shoulders", "neck_forward"), ("P1", "head_only", "good"), ("P2", "shoulders", "good")]:
        w = SegmentWriter(tmp_path, pid, framing, pose, STARTED)
        w.add(record())
        w.finish()
    w = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED.replace(minute=30))
    w.add(record())
    w.finish()
    assert len(read_dataset(tmp_path)) == 4


def test_failed_rerecord_keeps_previous_file(tmp_path):
    old = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED)
    old.add(record())
    kept = old.finish()
    assert SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED.replace(minute=30)).finish() is None
    gone = SegmentWriter(tmp_path, "P1", "shoulders", "good", STARTED.replace(minute=31))
    gone.add(record())
    gone.discard()
    assert list((tmp_path / "P1" / "shoulders").glob("good-*.jsonl.gz")) == [kept]


def test_participant_progress_counts_frames(tmp_path):
    for framing, pose, n in [("shoulders", "baseline", 3), ("shoulders", "good", 2), ("head_only", "closer", 1)]:
        w = SegmentWriter(tmp_path, "P1", framing, pose, STARTED)
        for i in range(n):
            w.add(record(i))
        w.finish()
    other = SegmentWriter(tmp_path, "P2", "shoulders", "good", STARTED)
    other.add(record())
    other.finish()
    assert participant_progress(tmp_path, "P1") == {"shoulders/baseline": 3, "shoulders/good": 2, "head_only/closer": 1}
    assert participant_progress(tmp_path, "P5") == {}


def test_participant_progress_rejects_bad_participant(tmp_path):
    with pytest.raises(ValueError):
        participant_progress(tmp_path, "../x")


def test_slouch_segment_rejected(tmp_path):
    """2026-11-16: 상체 숙이기는 목 빼기로 합쳐 더 찍지 않는다."""
    with pytest.raises(ValueError):
        SegmentWriter(tmp_path, "P1", "shoulders", "slouch", STARTED)


def test_four_classes():
    from posture.poses import BAD_CLASSES, CLASSES

    assert CLASSES == ("good", "closer", "neck_forward", "looking_down")
    assert BAD_CLASSES == ("neck_forward",)
