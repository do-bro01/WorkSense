"""평가 집계 (PROJECT_GUIDE.md 11장): 묶은 알림과 따로 알림을 비교한다.

끝난 작업 세션을 그 세션이 시작될 때의 알림 방식으로 나누고, 세션 안에서 낸 권고를 센다.
알림 방식은 세션 사이(하루 단위)에 바꾸는 것을 전제로 한다. 세션 도중에 바꾸면 mixed_sessions로 알려준다.

    uv run python scripts/evaluation_report.py
"""

from dataclasses import dataclass
from datetime import datetime

from backend.app.database.db import Database

MODES = ("combined", "separate")
LABELS = {"combined": "묶은 알림", "separate": "따로 알림"}


@dataclass
class ModeStats:
    mode: str
    sessions: int = 0
    mixed_sessions: int = 0  # 세션 도중 알림 방식이 바뀐 세션 (집계가 부정확할 수 있다)
    work_minutes: float = 0.0
    alerts: int = 0
    followed: int = 0
    ignored: int = 0
    pending: int = 0
    inappropriate: int = 0

    @property
    def alerts_per_hour(self) -> float | None:
        return self.alerts / (self.work_minutes / 60) if self.work_minutes > 0 else None

    @property
    def recovery_rate(self) -> float | None:
        """판단이 끝난 권고 중 따른 비율."""
        decided = self.followed + self.ignored
        return self.followed / decided if decided else None

    @property
    def inappropriate_rate(self) -> float | None:
        return self.inappropriate / self.alerts if self.alerts else None


def _mode_at(changes: list[tuple[datetime, str]], t: datetime) -> str:
    mode = "combined"
    for at, m in changes:
        if at > t:
            break
        mode = m
    return mode


def mode_stats(db: Database) -> list[ModeStats]:
    changes = db.notify_mode_changes()
    stats = {m: ModeStats(m) for m in MODES}
    for session in db.recent_sessions(100_000):
        s = stats[_mode_at(changes, session.started_at)]
        s.sessions += 1
        s.work_minutes += session.work_minutes
        if any(session.started_at < at <= session.ended_at for at, _ in changes):
            s.mixed_sessions += 1
        for rec in db.interventions_between(session.started_at, session.ended_at):
            s.alerts += 1
            s.inappropriate += rec.inappropriate
            setattr(s, rec.outcome.value, getattr(s, rec.outcome.value) + 1)
    return [stats[m] for m in MODES]


def compare(stats: dict[str, ModeStats]) -> float | None:
    """묶은 알림이 따로 알림보다 작업 시간당 알림 수를 얼마나 줄였는지 (0.3이면 30% 감소)."""
    combined, separate = stats["combined"].alerts_per_hour, stats["separate"].alerts_per_hour
    if combined is None or not separate:
        return None
    return 1 - combined / separate


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def render_markdown(stats_list: list[ModeStats]) -> str:
    stats = {s.mode: s for s in stats_list}
    lines = [
        "| 알림 방식 | 세션 | 작업 시간 | 권고 | 시간당 권고 | 따름 / 무시 / 판단 중 | 회복 비율 | 부적절 비율 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in stats_list:
        per_hour = "-" if s.alerts_per_hour is None else f"{s.alerts_per_hour:.2f}"
        lines.append(
            f"| {LABELS[s.mode]} | {s.sessions} | {s.work_minutes / 60:.1f}시간 | {s.alerts} | {per_hour} |"
            f" {s.followed} / {s.ignored} / {s.pending} | {_pct(s.recovery_rate)} | {_pct(s.inappropriate_rate)} |"
        )
    reduction = compare(stats)
    combined = stats["combined"]
    lines += [
        "",
        f"- 알림 수 감소 (묶은 알림, 목표 30% 이상): **{_pct(reduction)}**",
        f"- 잘못된 알림 비율 (묶은 알림, 목표 20% 이하): **{_pct(combined.inappropriate_rate)}**",
        f"- 회복 비율 (목표: 따로 알림과 같거나 높게): 묶은 {_pct(combined.recovery_rate)} / 따로 {_pct(stats['separate'].recovery_rate)}",
    ]
    mixed = sum(s.mixed_sessions for s in stats_list)
    if mixed:
        lines.append(f"- 주의: 세션 도중 알림 방식을 바꾼 세션이 {mixed}개 있다. 시작할 때의 방식으로 셌다")
    return "\n".join(lines)
