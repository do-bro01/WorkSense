"""서버로 보내는 자세 샘플 만들기 (데이터형식.md 2번). 카메라·서버 없이 테스트할 수 있게 순수하게 둔다."""

from dataclasses import dataclass
from datetime import datetime

from posture.features import AbsoluteFeatures, to_relative
from posture.poses import BAD_CLASSES, CLASSES


def class_fields(probs: dict[str, float], model: str) -> dict:
    """모델 확률 → 서버 샘플 필드 (데이터형식 v1.3). label·bad_prob은 서버의 기존 판정 순서가 그대로 쓴다.

    나쁜 자세는 목 빼기뿐이다 (2026-11-16 상체 숙이기를 합침). 아래 보기는 label good이고, 서버가 시간을 따로 센다.
    """
    total = sum(max(probs.get(c, 0.0), 0.0) for c in CLASSES) or 1.0
    norm = {c: max(probs.get(c, 0.0), 0.0) / total for c in CLASSES}
    top = max(CLASSES, key=lambda c: norm[c])
    rounded = {c: round(v, 4) for c, v in norm.items()}
    rounded[top] = round(rounded[top] + 1.0 - sum(rounded.values()), 4)  # 반올림 오차를 가장 큰 칸에 몰아 합을 1로
    bad = sum(norm[c] for c in BAD_CLASSES)
    return {
        "posture_class": top,
        "class_probs": rounded,
        "model": model,
        "label": "bad" if top in BAD_CLASSES else "good",
        "bad_prob": round(bad, 4),
    }


def average_probs(items: list[dict[str, float]]) -> dict[str, float] | None:
    """가끔 켜기 한 번에 분석한 여러 장의 확률 평균. 비어 있으면 None."""
    if not items:
        return None
    return {c: sum(p.get(c, 0.0) for p in items) / len(items) for c in CLASSES}


def make_sample(
    captured_at: datetime,
    camera_mode: str,
    *,
    status: str | None = None,
    features: dict | None = None,
    calibration_id: int | None = None,
    pause_reason: str | None = None,
    model_fields: dict | None = None,
) -> dict:
    """POST /api/posture 본문. status를 안 주면 features가 있을 때 ok, 없을 때 no_person.

    필드 조합 규칙(어기면 서버가 422): ok만 features를 갖고, paused는 pause_reason이 반드시 있다.
    model_fields(class_fields 결과)는 학습한 모델이 있을 때만, status가 ok일 때만 붙인다.
    """
    status = status or ("ok" if features is not None else "no_person")
    if (status == "ok") != (features is not None):
        raise ValueError("features는 status가 ok일 때만, 반드시 함께 보낸다")
    if (status == "paused") != (pause_reason is not None):
        raise ValueError("pause_reason은 status가 paused일 때만, 반드시 함께 보낸다")
    if model_fields is not None and status != "ok":
        raise ValueError("모델 분류 결과는 status가 ok일 때만 보낸다")

    sample = {"captured_at": captured_at.isoformat(), "status": status, "camera_mode": camera_mode}
    if features is not None:
        sample["features"] = features
    if pause_reason is not None:
        sample["pause_reason"] = pause_reason
    if calibration_id is not None:
        sample["calibration_id"] = calibration_id
    if model_fields is not None:
        sample |= model_fields
    return sample


@dataclass(frozen=True)
class Analyzer:
    """기준값 하나를 들고, 한 번의 분석 결과(절대값)를 서버 샘플로 바꾼다. 기준값이 바뀌면 새로 만든다."""

    calibration_id: int
    baseline: AbsoluteFeatures
    camera_mode: str

    def sample(self, features: AbsoluteFeatures | None, captured_at: datetime, model_fields: dict | None = None) -> dict:
        """얼굴을 못 찾은 프레임(None)은 no_person. 자리 비움 판단은 서버가 시간으로 한다."""
        if features is None:
            return make_sample(captured_at, self.camera_mode, status="no_person")
        return make_sample(
            captured_at,
            self.camera_mode,
            features=to_relative(features, self.baseline),
            calibration_id=self.calibration_id,
            model_fields=model_fields,
        )
