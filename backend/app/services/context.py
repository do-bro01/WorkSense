"""현재 상황을 모아 Context Engine에 넣고, 권고를 관리한다."""

from datetime import datetime, timedelta

from backend.app.analysis.context import ContextConfig, Recommender, Situation, StepResult, co2_trend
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
        self.recommender = Recommender(cfg)
        self.last: StepResult | None = None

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
        )

    def evaluate(self, now: datetime) -> StepResult:
        """지금 상황을 판단한다. 새로 낸 권고는 result.issued에 담긴다 (알림·개입 로그는 여기에 붙인다)."""
        self.session.close_if_idle(now)
        self.last = self.recommender.step(self.situation(now))
        return self.last
