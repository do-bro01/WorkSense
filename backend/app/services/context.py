"""현재 상황을 모아 Context Engine에 넣고, 권고와 개입 로그를 관리한다."""

from datetime import datetime, timedelta

from backend.app.analysis.context import ContextConfig, Recommender, Situation, StepResult, co2_trend
from backend.app.analysis.intervention import PENDING, Baseline, IgnorePenalty, PendingIntervention, judge
from backend.app.database.db import Database
from backend.app.schemas import PostureStatus
from backend.app.services.environment import EnvironmentMonitor
from backend.app.services.posture import PostureMonitor
from backend.app.services.session import SessionMonitor


def _round(value: float | None) -> int | None:
    return round(value) if value is not None else None


class ContextService:
    def __init__(
        self,
        cfg: ContextConfig,
        db: Database,
        environment: EnvironmentMonitor,
        posture: PostureMonitor,
        session: SessionMonitor,
    ):
        self.cfg = cfg
        self.db = db
        self.environment = environment
        self.posture = posture
        self.session = session
        self.penalty = IgnorePenalty(cfg.interventions)
        self.recommender = Recommender(cfg, cooldown_multiplier=self.penalty.multiplier)
        self.last: StepResult | None = None

        # 서버를 다시 켰을 때: 판단 중이던 권고, 마지막 권고 시각(쿨다운), 연속 무시 횟수를 되살린다
        self.pending: list[PendingIntervention] = db.pending_interventions()
        self.recommender.restore(*db.last_issued())
        for action, outcome in db.decided_outcomes():
            self.penalty.record(action, outcome)

    def situation(self, now: datetime) -> Situation:
        snap = self.session.tracker.view(now)
        sample = self.db.latest_posture()
        paused = sample is not None and sample.status in (PostureStatus.paused, PostureStatus.camera_unavailable)

        window = timedelta(minutes=self.cfg.issues.co2_trend_window_min)
        points = [(t, r.co2_ppm) for t, r in self.db.sensors_since(now - window) if r.co2_ppm is not None]

        env = self.environment
        return Situation(
            now=now,
            session_active=snap.active,
            on_break=snap.on_break,
            paused=paused,
            work_minutes=snap.work_minutes,
            sitting_minutes=snap.sitting_minutes,
            posture_state=self.posture.state(now),
            posture_since=self.posture.since(now),
            # 권고 이유에는 상태 판단과 같은 평활화 값을 쓴다 (원시값은 순간적으로 튈 수 있다)
            co2_ppm=_round(env.smoothed("co2_ppm")),
            co2_state=env.state("co2_ppm"),
            co2_since=env.since("co2_ppm"),
            co2_trend=co2_trend(points, now, self.cfg.issues.co2_trend_window_min, self.cfg.issues.co2_trend_ppm_per_min),
            temperature_c=env.smoothed("temperature_c"),
            temperature_state=env.state("temperature_c"),
            humidity_pct=env.smoothed("humidity_pct"),
            humidity_state=env.state("humidity_pct"),
            illuminance_lux=env.smoothed("illuminance_lux"),
            light_state=env.state("illuminance_lux"),
            break_count=snap.break_count,
        )

    def evaluate(self, now: datetime) -> StepResult:
        """지금 상황을 판단한다. 새로 낸 권고는 개입 로그에 남기고, 판단 중인 권고의 결과를 갱신한다."""
        self.session.close_if_idle(now)
        sit = self.situation(now)
        result = self.recommender.step(sit)
        if result.issued:
            baseline = Baseline(break_count=sit.break_count, co2_ppm=sit.co2_ppm)
            new_id = self.db.insert_intervention(result.issued, result.issued_rule_id, baseline)
            self.pending.append(PendingIntervention(new_id, result.issued.action, result.issued.issued_at, baseline))
        self._judge_pending(sit)
        self.last = result
        return result

    def _judge_pending(self, sit: Situation) -> None:
        still = []
        for p in self.pending:
            outcome = judge(p, sit, self.cfg.interventions)
            if outcome == PENDING:
                still.append(p)
                continue
            self.db.set_intervention_outcome(p.id, outcome, sit.now)
            self.penalty.record(p.action, outcome)
        self.pending = still
