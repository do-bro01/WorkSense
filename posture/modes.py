"""카메라 모드와 일시정지 판단 (docs/specs/자세분석_프로세스.md 5장). 카메라·서버 없이 테스트할 수 있게 순수하게 둔다."""

from posture.features import AbsoluteFeatures, baseline_from

MIN_FACE_SHARE = 0.5  # 가끔 켜기 한 번에 얼굴을 찾은 장이 이 비율보다 적으면 사람 없음으로 본다


def default_mode(platform: str) -> str:
    """윈도우는 카메라를 한 앱만 쓸 수 있어서 가끔 켜기, 나머지는 계속 켜기 (PROJECT_GUIDE 카메라 모드)."""
    return "interval" if platform == "win32" else "continuous"


def pause_reason(control: dict | None) -> str | None:
    """GET /api/control 응답으로 카메라를 닫아야 하는 이유. 멈출 필요가 없거나 서버를 못 읽었으면 None.

    대시보드 일시정지(회의·사용자)가 화면 잠금보다 먼저다.
    """
    if not control:
        return None
    if control.get("paused"):
        return control.get("pause_reason") or "user"
    if control.get("screen_locked"):
        return "screen_locked"
    return None


def combine_burst(items: list[AbsoluteFeatures | None]) -> AbsoluteFeatures | None:
    """가끔 켜기 한 번에 분석한 여러 장을 중앙값 하나로. 얼굴을 찾은 장이 절반 미만이면 None (사람 없음).

    어깨 값은 기준값과 같은 규칙으로, 얼굴을 찾은 장의 절반 넘게 보였을 때만 남긴다.
    """
    found = [f for f in items if f is not None]
    if not found or len(found) < len(items) * MIN_FACE_SHARE:
        return None
    return baseline_from(found)
