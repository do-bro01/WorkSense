"""현재 상황을 모아 Context Engine에 넣고, 권고와 개입 로그를 관리한다."""

from collections.abc import Callable
from datetime import datetime, timedelta

from backend.app.analysis.context import COMBINED, ContextConfig, Recommender, Situation, StepResult, co2_trend
from backend.app.analysis.control import Control
from backend.app.analysis.intervention import PENDING, Baseline, IgnorePenalty, PendingIntervention, judge
from backend.app.database.db import Database
from backend.app.notify import notification_text
from backend.app.screen_lock import ScreenLockMonitor
from backend.app.schemas import InterventionRecord, PostureStatus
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
        sensor_stale_sec: float = 60,
        control: Control | None = None,
        notify: Callable[[str, str], object] | None = None,
        screen_lock: ScreenLockMonitor | None = None,
    ):
        self.cfg = cfg
        self.control = control if control is not None else Control(0)
        self.notify = notify  # 새 권고를 데스크톱 알림으로 보낸다. None이면 보내지 않는다
        self.screen_lock = screen_lock
        self.sensor_stale_sec = sensor_stale_sec
        self.db = db
        self.environment = environment
        self.posture = posture
        self.session = session
        self.penalty = IgnorePenalty(cfg.interventions)
        self.recommender = Recommender(cfg, cooldown_multiplier=self.penalty.multiplier)
        self.last: StepResult | None = None
        # 알림 방식: 마지막으로 바꾼 값 (없으면 묶은 알림)
        changes = db.notify_mode_changes()
        self.notify_mode, self.notify_mode_changed_at = (changes[-1][1], changes[-1][0]) if changes else (COMBINED, None)

        # 서버를 다시 켰을 때: 판단 중이던 권고, 마지막 권고 시각(쿨다운), 연속 무시 횟수를 되살린다
        self.pending: list[PendingIntervention] = db.pending_interventions()
        self.recommender.restore(*db.last_issued())
        for action, outcome, response in db.decided_outcomes():
            self.penalty.record(action, outcome, response)
        self.responses: dict[int, str] = db.user_responses([p.id for p in self.pending if p.id is not None])

    def sensor_fresh(self, now: datetime) -> bool:
        """마지막 센서값이 sensor_stale_sec 안에 들어왔는가. 끊겼으면 환경 상태를 쓰지 않는다."""
        latest = self.db.latest_sensor()
        return latest is not None and (now - latest[0]).total_seconds() <= self.sensor_stale_sec

    def metric_fresh(self, metric: str, now: datetime) -> bool:
        """그 지표의 값이 sensor_stale_sec 안에 들어왔는가.

        센서 전체가 끊긴 경우뿐 아니라, ESP32를 다시 켜서 CO2 센서가 예열 중이거나 한 센서만 계속
        읽기에 실패해 null만 오는 경우에도 오래된 상태로 판단하지 않게 한다.
        """
        at = self.environment.last_value_at(metric)
        return at is not None and (now - at).total_seconds() <= self.sensor_stale_sec

    def screen_locked(self) -> bool:
        return self.screen_lock is not None and self.screen_lock.locked()

    def situation(self, now: datetime) -> Situation:
        snap = self.session.tracker.view(now)
        sample = self.db.latest_posture()
        # 대시보드에서 켠 일시정지는 자세 분석 프로세스가 반영하기 전이라도 바로 적용한다
        # 화면이 잠겨 있으면 알림을 보내도 볼 사람이 없다
        paused = self.control.state(now).paused or self.screen_locked() or (
            sample is not None and sample.status in (PostureStatus.paused, PostureStatus.camera_unavailable)
        )

        window = timedelta(minutes=self.cfg.issues.co2_trend_window_min)
        points = [(t, r.co2_ppm) for t, r in self.db.sensors_since(now - window) if r.co2_ppm is not None]

        env = self.environment

        def state(metric: str) -> str | None:
            return env.state(metric) if self.metric_fresh(metric, now) else None

        def value(metric: str) -> float | None:
            return env.smoothed(metric) if self.metric_fresh(metric, now) else None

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
            # 센서가 끊겼거나 그 지표만 값이 안 오면 마지막 값으로 판단하지 않는다 (오래된 CO2로 환기 권고를 내지 않게)
            co2_ppm=_round(value("co2_ppm")),
            co2_state=state("co2_ppm"),
            co2_since=env.since("co2_ppm"),
            co2_trend=co2_trend(points, now, self.cfg.issues.co2_trend_window_min, self.cfg.issues.co2_trend_ppm_per_min),
            temperature_c=value("temperature_c"),
            temperature_state=state("temperature_c"),
            humidity_pct=value("humidity_pct"),
            humidity_state=state("humidity_pct"),
            illuminance_lux=value("illuminance_lux"),
            light_state=state("illuminance_lux"),
            break_count=snap.break_count,
            posture_kind=self.posture.bad_kind(now),
            looking_down_minutes=self.posture.looking_down_minutes(now),
            looking_down_caution_min=self.posture.tracker.rule.looking_down.caution_after_min,
        )

    def set_notify_mode(self, mode: str, now: datetime) -> None:
        self.db.set_notify_mode(mode, now)
        self.notify_mode, self.notify_mode_changed_at = mode, now

    def evaluate(self, now: datetime) -> StepResult:
        """지금 상황을 판단한다. 새로 낸 권고는 개입 로그에 남기고, 판단 중인 권고의 결과를 갱신한다."""
        self.session.close_if_idle(now)
        sit = self.situation(now)
        result = self.recommender.step(sit, self.notify_mode)
        baseline = Baseline(break_count=sit.break_count, co2_ppm=sit.co2_ppm)
        for rec, rule_id in result.new:  # 묶은 알림은 많아야 1개, 따로 알림은 문제마다
            new_id = self.db.insert_intervention(rec, rule_id, baseline, self.notify_mode)
            rec.intervention_id = new_id  # 화면의 반응 버튼이 이 번호로 응답한다
            self.pending.append(PendingIntervention(new_id, rec.action, rec.issued_at, baseline))
            if self.notify:
                self.notify(*notification_text(rec))
        self._judge_pending(sit)
        self.last = result
        return result

    def respond(self, intervention_id: int, response: str, now: datetime) -> InterventionRecord | None:
        """반응 버튼. 그 권고가 지금 화면에 있으면 내리고, 10분 뒤에면 미룬다. 없는 번호면 None."""
        if not self.db.set_intervention_response(intervention_id, response, now):
            return None
        record = self.db.get_intervention(intervention_id)
        self.responses[intervention_id] = response
        if self.recommender.is_displayed(intervention_id):
            if response == "done":
                self.recommender.done(now)
            else:
                self.recommender.snooze(record.rule_id, now + timedelta(minutes=self.cfg.snooze_min))
        return record

    def _judge_pending(self, sit: Situation) -> None:
        still = []
        for p in self.pending:
            outcome = judge(p, sit, self.cfg.interventions)
            if outcome == PENDING:
                still.append(p)
                continue
            self.db.set_intervention_outcome(p.id, outcome, sit.now)
            self.penalty.record(p.action, outcome, self.responses.pop(p.id, None))
        self.pending = still
