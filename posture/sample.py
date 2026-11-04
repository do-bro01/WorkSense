"""서버로 보내는 자세 샘플 만들기 (데이터형식.md 2번). 카메라·서버 없이 테스트할 수 있게 순수하게 둔다."""

from dataclasses import dataclass
from datetime import datetime

from posture.features import AbsoluteFeatures, to_relative


def make_sample(
    captured_at: datetime,
    camera_mode: str,
    *,
    status: str | None = None,
    features: dict | None = None,
    calibration_id: int | None = None,
    pause_reason: str | None = None,
) -> dict:
    """POST /api/posture 본문. status를 안 주면 features가 있을 때 ok, 없을 때 no_person.

    필드 조합 규칙(어기면 서버가 422): ok만 features를 갖고, paused는 pause_reason이 반드시 있다.
    분류기를 학습하기 전이라 bad_prob, label은 보내지 않는다.
    """
    status = status or ("ok" if features is not None else "no_person")
    if (status == "ok") != (features is not None):
        raise ValueError("features는 status가 ok일 때만, 반드시 함께 보낸다")
    if (status == "paused") != (pause_reason is not None):
        raise ValueError("pause_reason은 status가 paused일 때만, 반드시 함께 보낸다")

    sample = {"captured_at": captured_at.isoformat(), "status": status, "camera_mode": camera_mode}
    if features is not None:
        sample["features"] = features
    if pause_reason is not None:
        sample["pause_reason"] = pause_reason
    if calibration_id is not None:
        sample["calibration_id"] = calibration_id
    return sample


@dataclass(frozen=True)
class Analyzer:
    """기준값 하나를 들고, 한 번의 분석 결과(절대값)를 서버 샘플로 바꾼다. 기준값이 바뀌면 새로 만든다."""

    calibration_id: int
    baseline: AbsoluteFeatures
    camera_mode: str

    def sample(self, features: AbsoluteFeatures | None, captured_at: datetime) -> dict:
        """얼굴을 못 찾은 프레임(None)은 no_person. 자리 비움 판단은 서버가 시간으로 한다."""
        if features is None:
            return make_sample(captured_at, self.camera_mode, status="no_person")
        return make_sample(
            captured_at,
            self.camera_mode,
            features=to_relative(features, self.baseline),
            calibration_id=self.calibration_id,
        )
