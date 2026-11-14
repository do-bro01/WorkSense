"""개입 로그 판단 (PROJECT_GUIDE.md 8장).

알림 버튼 없이, 권고 후 window_min 안에 상황이 바뀌었는지로 사용자가 따랐는지 판단한다.
연속으로 무시된 권고는 쿨다운을 늘려 덜 자주 낸다 (알림 피로 줄이기).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from backend.app.analysis.context import InterventionConfig, Situation

PENDING, FOLLOWED, IGNORED = "pending", "followed", "ignored"


@dataclass(frozen=True)
class Baseline:
    """권고를 낸 순간의 값. 이 값과 비교해 변화를 본다."""

    break_count: int
    co2_ppm: int | None


@dataclass(frozen=True)
class PendingIntervention:
    id: int | None
    action: str
    issued_at: datetime
    baseline: Baseline


def _followed(p: PendingIntervention, sit: Situation, cfg: InterventionConfig) -> bool:
    action = p.action
    if action == "take_break_and_ventilate":
        if sit.on_break or sit.break_count > p.baseline.break_count:
            return True
        # 창문만 열고 자리로 돌아와 자세를 고친 경우도 따른 것으로 본다
        before, now = p.baseline.co2_ppm, sit.co2_ppm
        dropped = before is not None and now is not None and before - now >= cfg.co2_drop_ppm
        return dropped and sit.posture_state == "good"
    if action == "take_break":
        return sit.on_break or sit.break_count > p.baseline.break_count
    if action == "ventilate":
        if sit.co2_state != "ventilate":
            return True
        before, now = p.baseline.co2_ppm, sit.co2_ppm
        return before is not None and now is not None and before - now >= cfg.co2_drop_ppm
    if action == "fix_posture":
        return sit.posture_state == "good"
    if action == "look_up":
        return sit.looking_down_minutes == 0  # 아래 보기 시간이 초기화됐다 (30초 넘게 고개를 들었다)
    if action == "turn_on_light":
        return sit.light_state == "ok"
    if action in ("cool_down", "warm_up"):
        return sit.temperature_state == "ok"
    if action in ("lower_humidity", "raise_humidity"):
        return sit.humidity_state == "ok"
    return False


def judge(p: PendingIntervention, sit: Situation, cfg: InterventionConfig) -> str:
    if _followed(p, sit, cfg):
        return FOLLOWED
    if sit.now - p.issued_at >= timedelta(minutes=cfg.window_min):
        return IGNORED
    return PENDING


@dataclass
class IgnorePenalty:
    """권고별로 연속으로 무시된 횟수를 세고, 쿨다운 배율을 정한다."""

    cfg: InterventionConfig
    streak: dict[str, int] = field(default_factory=dict)

    def record(self, action: str, outcome: str, user_response: str | None = None) -> None:
        """user_response: '했습니다'(done)는 따른 것으로, '10분 뒤에'(snooze)는 세지 않는다."""
        if user_response == "snooze":
            return
        if user_response == "done":
            outcome = FOLLOWED
        if outcome == FOLLOWED:
            self.streak[action] = 0
        elif outcome == IGNORED:
            self.streak[action] = self.streak.get(action, 0) + 1

    def multiplier(self, action: str) -> float:
        over = self.streak.get(action, 0) - self.cfg.ignore_streak + 1
        if over <= 0:
            return 1.0
        return min(self.cfg.cooldown_multiplier**over, self.cfg.max_multiplier)
