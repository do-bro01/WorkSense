"""자세 모델 데이터 수집 파일 (설계 4.3). 영상·이미지는 저장하지 않고 점 좌표와 라벨만 쓴다.

    data/dataset/<participant>/<framing>/<pose>-<YYYYmmddTHHMMSS>.jsonl.gz

한 줄이 한 프레임이다. 구간(자세 하나를 90초 기록한 것)마다 파일 하나다.
카메라와 MediaPipe 없이 테스트할 수 있게 순수하게 둔다.
"""

import gzip
import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from posture.download_models import ROOT
from posture.features import AbsoluteFeatures, Landmarks, Point
from posture.poses import CLASSES

DATASET_DIR = ROOT / "data" / "dataset"
FRAMINGS = ("shoulders", "head_only")  # 어깨 보이게 / 머리만 나오게
SEGMENT_POSES = ("baseline",) + CLASSES  # baseline은 그 참가자·구도의 바른 자세 기준값을 구하는 30초 구간
_PARTICIPANT = re.compile(r"P[0-9]{1,3}")
_SUFFIX = ".jsonl.gz"


def valid_participant(pid: str) -> bool:
    """참가자 번호는 P1~P999만 받는다. 경로로 쓰이므로 다른 문자는 막는다."""
    return isinstance(pid, str) and _PARTICIPANT.fullmatch(pid) is not None


def _r(v: float) -> float:
    return round(float(v), 4)


def frame_record(t: datetime, lm: Landmarks, features: AbsoluteFeatures) -> dict:
    return {
        "t": t.isoformat(),
        "image": {"w": lm.image_width, "h": lm.image_height},
        "face": [[_r(c) for c in p] for p in lm.face_mesh] if lm.face_mesh else None,
        "pose": [[_r(c) for c in p] for p in lm.pose_points] if lm.pose_points else None,
        "rotation": [[_r(c) for c in row] for row in lm.rotation] if lm.rotation else None,
        "abs_features": {k: (_r(v) if v is not None else None) for k, v in asdict(features).items()},
    }


def record_landmarks(record: dict) -> Landmarks:
    """저장한 프레임 → Landmarks. 특징값에 쓰는 점은 posture/landmarks.py와 같은 번호로 다시 뽑는다."""
    w, h = record["image"]["w"], record["image"]["h"]
    face, pose = record.get("face"), record.get("pose")

    def px(p, visibility: float = 1.0) -> Point:
        return Point(p[0] * w, p[1] * h, visibility)

    return Landmarks(
        face_left=px(face[234]) if face else None,
        face_right=px(face[454]) if face else None,
        forehead=px(face[10]) if face else None,
        rotation=record.get("rotation"),
        nose=px(pose[0], pose[0][3]) if pose else None,
        shoulder_a=px(pose[11], pose[11][3]) if pose else None,
        shoulder_b=px(pose[12], pose[12][3]) if pose else None,
        image_width=w,
        image_height=h,
        face_mesh=tuple(tuple(p) for p in face) if face else None,
        pose_points=tuple(tuple(p) for p in pose) if pose else None,
    )


def record_features(record: dict) -> AbsoluteFeatures:
    return AbsoluteFeatures(**record["abs_features"])


class SegmentWriter:
    """구간 하나를 메모리에 모았다가 끝날 때 한 번에 쓴다 (90초 × 초당 8회 ≈ 720줄)."""

    def __init__(self, root: Path, participant: str, framing: str, pose: str, started: datetime):
        if not valid_participant(participant):
            raise ValueError(f"참가자 번호는 P1~P999 형식이어야 합니다: {participant!r}")
        if framing not in FRAMINGS:
            raise ValueError(f"구도는 {FRAMINGS} 중 하나여야 합니다: {framing!r}")
        if pose not in SEGMENT_POSES:
            raise ValueError(f"자세는 {SEGMENT_POSES} 중 하나여야 합니다: {pose!r}")
        self.path = Path(root) / participant / framing / f"{pose}-{started.strftime('%Y%m%dT%H%M%S')}{_SUFFIX}"
        self.pose = pose
        self._records: list[dict] = []
        self._done = False

    @property
    def count(self) -> int:
        return len(self._records)

    def add(self, record: dict) -> None:
        if not self._done:
            self._records.append(record)

    def finish(self) -> Path | None:
        """파일을 쓰고 경로를 돌려준다. 프레임이 하나도 없으면(얼굴을 못 찾음) 파일을 만들지 않고 None."""
        if self._done or not self._records:
            self._done = True
            return None
        self._done = True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            for r in self._records:
                f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
        os.replace(tmp, self.path)
        # 다시 찍기: 같은 참가자·구도·자세의 예전 파일은 새 파일로 바꾼다. 새 기록이 실패하면 여기까지 오지 않아 예전 파일이 남는다
        for old in self.path.parent.glob(f"{self.pose}-*{_SUFFIX}"):
            if old != self.path and _pose_of(old) == self.pose:
                old.unlink(missing_ok=True)
        return self.path

    def discard(self) -> None:
        self._records.clear()
        self._done = True


@dataclass
class Segment:
    participant: str
    framing: str
    pose: str
    path: Path
    frames: list[dict]


def _pose_of(path: Path) -> str:
    return path.name[: -len(_SUFFIX)].rsplit("-", 1)[0]


def participant_progress(root: Path, participant: str) -> dict[str, int]:
    """그 참가자가 저장한 구간 {"<구도>/<자세>": 프레임 수}. 수집 화면이 이것으로 진행 상황을 보여 준다."""
    if not valid_participant(participant):
        raise ValueError(f"참가자 번호는 P1~P999 형식이어야 합니다: {participant!r}")
    out = {}
    for path in sorted((Path(root) / participant).glob(f"*/*{_SUFFIX}")):
        framing, pose = path.parent.name, _pose_of(path)
        if framing not in FRAMINGS or pose not in SEGMENT_POSES:
            continue
        with gzip.open(path, "rt", encoding="utf-8") as f:
            out[f"{framing}/{pose}"] = sum(1 for line in f if line.strip())
    return out


def read_dataset(root: Path) -> list[Segment]:
    """root 아래의 구간 파일을 모두 읽는다. 형식에 맞지 않는 파일은 건너뛴다."""
    out = []
    root = Path(root)
    for path in sorted(root.glob(f"*/*/*{_SUFFIX}")):
        participant, framing = path.parent.parent.name, path.parent.name
        pose = _pose_of(path)
        if not valid_participant(participant) or framing not in FRAMINGS or pose not in SEGMENT_POSES:
            continue
        with gzip.open(path, "rt", encoding="utf-8") as f:
            frames = [json.loads(line) for line in f if line.strip()]
        out.append(Segment(participant, framing, pose, path, frames))
    return out
