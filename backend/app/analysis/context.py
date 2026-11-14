"""Context Engine (PROJECT_GUIDE.md 8장).

1. 활성 문제 목록을 만든다: 각 신호를 {종류, 심각도, 상태, 지속 시간, 추세}로 모은다.
2. 규칙(backend/config/context.yaml)을 위에서부터 보고 처음 맞는 규칙 하나만 권고한다.
3. 알림을 제어한다: 쿨다운, 권고 사이 최소 간격, 자리 비움·휴식·일시정지 중 보류.

모든 판단은 Situation에 담긴 값과 시각으로만 한다. 현재 시각을 직접 읽지 않는다.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from backend.app.schemas import Issue, IssueType, Recommendation, Severity, Trend

SEVERITY_ORDER = {Severity.caution: 1, Severity.warning: 2, Severity.bad: 3}


# ---------- 설정 ----------


@dataclass(frozen=True)
class IssueConfig:
    sitting_caution_min: float
    sitting_warning_min: float
    co2_trend_window_min: float
    co2_trend_ppm_per_min: float


@dataclass(frozen=True)
class Requirement:
    type: IssueType
    min_severity: Severity | None = None
    state: str | None = None
    trend: Trend | None = None
    min_since_min: float | None = None


@dataclass(frozen=True)
class Rule:
    id: str
    action: str
    message: str
    cooldown_min: float
    require: tuple[Requirement, ...]
    min_work_min: float = 0


@dataclass(frozen=True)
class InterventionConfig:
    window_min: float
    co2_drop_ppm: float
    ignore_streak: int
    cooldown_multiplier: float
    max_multiplier: float
    escalate_co2_ppm: float = 500  # 무시가 이어졌어도 CO2가 이만큼 더 오르면 늘어난 배율 없이 다시 알린다


@dataclass(frozen=True)
class ContextConfig:
    issues: IssueConfig
    global_cooldown_min: float
    rules: tuple[Rule, ...]
    interventions: InterventionConfig
    snooze_min: float = 10  # "10분 뒤에"를 누르면 이만큼 뒤에 다시 알린다


# ---------- 입력 ----------


@dataclass
class Situation:
    now: datetime
    session_active: bool
    on_break: bool
    paused: bool
    work_minutes: float
    sitting_minutes: float
    posture_state: str
    posture_since: datetime | None
    co2_ppm: int | None
    co2_state: str | None
    co2_since: datetime | None
    co2_trend: str
    temperature_c: float | None
    temperature_state: str | None
    humidity_pct: float | None
    humidity_state: str | None
    illuminance_lux: float | None
    light_state: str | None
    break_count: int = 0  # 세션의 휴식 횟수 (휴식 권고를 따랐는지 판단에 쓴다)
    posture_kind: str | None = None  # 이어지는 나쁜 자세의 종류 (neck_forward / slouch). 모델이 없으면 None
    looking_down_minutes: float = 0.0  # 아래 보기가 이어진 분 (모델이 있을 때)
    looking_down_caution_min: float = 20.0  # posture.yaml looking_down.caution_after_min

    @property
    def hold(self) -> bool:
        """자리 비움·휴식·일시정지 중에는 권고를 내지 않는다."""
        return not self.session_active or self.on_break or self.paused


def _minutes_since(now: datetime, since: datetime | None) -> float:
    if since is None:
        return 0.0
    return round(max((now - since).total_seconds(), 0) / 60, 1)


# ---------- 1. 활성 문제 목록 ----------


def build_issues(sit: Situation, cfg: IssueConfig) -> list[Issue]:
    issues: list[Issue] = []

    if sit.posture_state in ("warning", "bad"):
        issues.append(
            Issue(
                type=IssueType.posture,
                severity=Severity(sit.posture_state),
                state=sit.posture_kind,  # 종류별 권고 문구 (규칙의 state 조건)에 쓴다
                since_min=_minutes_since(sit.now, sit.posture_since),
            )
        )

    co2_severity = {"caution": Severity.caution, "ventilate": Severity.warning}.get(sit.co2_state or "")
    if co2_severity:
        issues.append(
            Issue(
                type=IssueType.co2,
                severity=co2_severity,
                state=sit.co2_state,
                since_min=_minutes_since(sit.now, sit.co2_since),
                trend=Trend(sit.co2_trend),
            )
        )

    for issue_type, state, off_states in (
        (IssueType.temperature, sit.temperature_state, ("low", "high")),
        (IssueType.humidity, sit.humidity_state, ("low", "high")),
        (IssueType.light, sit.light_state, ("dark", "bright")),
    ):
        if state in off_states:
            issues.append(Issue(type=issue_type, severity=Severity.caution, state=state, since_min=0))

    if sit.session_active and not sit.on_break:
        sitting = None
        if sit.sitting_minutes >= cfg.sitting_warning_min:
            sitting = Severity.warning
        elif sit.sitting_minutes >= cfg.sitting_caution_min:
            sitting = Severity.caution
        if sitting:
            issues.append(Issue(type=IssueType.sitting, severity=sitting, since_min=round(sit.sitting_minutes, 1)))
        if sit.looking_down_minutes >= sit.looking_down_caution_min:
            issues.append(
                Issue(type=IssueType.looking_down, severity=Severity.caution, state="looking_down", since_min=round(sit.looking_down_minutes, 1))
            )

    return issues


def _slope_per_min(points: list[tuple[datetime, float]]) -> float | None:
    if len(points) < 3:
        return None
    xs = [(t - points[0][0]).total_seconds() / 60 for t, _ in points]
    ys = [float(v) for _, v in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom if denom else None


def co2_trend(points: list[tuple[datetime, float]], now: datetime, window_min: float, threshold: float) -> str:
    """최근 window_min분의 CO2 추세. 기울기 단위는 분당 ppm이고, 데이터가 부족하면 steady.

    전체 기울기만 보면 환기 직후에도 "상승 중"이 되므로, 최근 1/4 구간의 기울기도 본다.
    - 최근에 크게 떨어지면(threshold의 2배 이상) improving: 방금 환기했다
    - 전체가 오르고 최근에도 내려가지 않으면 worsening
    """
    start = now - timedelta(minutes=window_min)
    recent = [(t, v) for t, v in points if t >= start and v is not None]
    full = _slope_per_min(recent)
    if full is None or (recent[-1][0] - recent[0][0]).total_seconds() / 60 < window_min / 2:
        return Trend.steady.value
    tail = [(t, v) for t, v in recent if t >= now - timedelta(minutes=window_min / 4)]
    last = _slope_per_min(tail)
    if last is None:
        last = full
    if last <= -2 * threshold:
        return Trend.improving.value
    if full >= threshold and last >= 0:
        return Trend.worsening.value
    if full <= -threshold:
        return Trend.improving.value
    return Trend.steady.value


# ---------- 2. 규칙 선택 ----------


@dataclass(frozen=True)
class Match:
    rule: Rule
    issues: tuple[Issue, ...]


def _requirement_met(req: Requirement, issue: Issue) -> bool:
    if req.min_severity and SEVERITY_ORDER[issue.severity] < SEVERITY_ORDER[req.min_severity]:
        return False
    if req.state and issue.state != req.state:
        return False
    if req.trend and issue.trend != req.trend:
        return False
    if req.min_since_min is not None and issue.since_min < req.min_since_min:
        return False
    return True


def rule_matches(rule: Rule, issues: list[Issue], sit: Situation) -> Match | None:
    if sit.work_minutes < rule.min_work_min:
        return None
    by_type = {i.type: i for i in issues}
    used = []
    for req in rule.require:
        issue = by_type.get(req.type)
        if issue is None or not _requirement_met(req, issue):
            return None
        used.append(issue)
    return Match(rule, tuple(used))


def first_matching_rule(issues: list[Issue], sit: Situation, rules: tuple[Rule, ...]) -> Match | None:
    for rule in rules:
        match = rule_matches(rule, issues, sit)
        if match:
            return match
    return None


def single_issue_matches(issues: list[Issue], sit: Situation, rules: tuple[Rule, ...]) -> list[Match]:
    """따로 알림 모드: 문제마다 그 문제 하나만 보는 규칙 중 처음 맞는 것."""
    out = []
    for issue in issues:
        for rule in rules:
            if len(rule.require) == 1 and rule.require[0].type is issue.type:
                match = rule_matches(rule, [issue], sit)
                if match:
                    out.append(match)
                    break
    return out


POSTURE_KIND_NAMES = {"neck_forward": "목 빼기", "slouch": "상체 숙이기"}


def _duration(minutes: float) -> str:
    m = int(round(minutes))
    return f"{m // 60}시간 {m % 60}분" if m >= 60 else f"{m}분"


def reasons_for(match: Match, sit: Situation) -> list[str]:
    out = []
    for issue in match.issues:
        if issue.type is IssueType.posture:
            name = POSTURE_KIND_NAMES.get(issue.state or "", "나쁜 자세")
            out.append(f"{name} {_duration(issue.since_min)} 지속" if issue.since_min >= 1 else "자세가 화면 쪽으로 숙여짐")
        elif issue.type is IssueType.looking_down:
            out.append(f"아래 보기 {_duration(issue.since_min)} 지속")
        elif issue.type is IssueType.co2 and sit.co2_ppm is not None:
            out.append(f"CO2 {sit.co2_ppm:,}ppm" + (" 상승 중" if issue.trend is Trend.worsening else ""))
        elif issue.type is IssueType.sitting:
            out.append(f"연속 작업 {_duration(issue.since_min)}")
        elif issue.type is IssueType.temperature and sit.temperature_c is not None:
            out.append(f"실내 {sit.temperature_c:.1f}°C")
        elif issue.type is IssueType.humidity and sit.humidity_pct is not None:
            out.append(f"습도 {sit.humidity_pct:.0f}%")
        elif issue.type is IssueType.light and sit.illuminance_lux is not None:
            out.append(f"조도 {sit.illuminance_lux:.0f}lux")
    return out


# ---------- 3. 알림 제어 ----------


COMBINED = "combined"  # 묶은 알림: 행동 하나 (기본)
SEPARATE = "separate"  # 따로 알림: 문제마다 하나 (평가에서 비교하는 기준 방식)


@dataclass(frozen=True)
class StepResult:
    issues: list[Issue]
    current: Recommendation | None  # 지금 화면에 보여줄 권고
    new: tuple[tuple[Recommendation, str], ...] = ()  # 이번에 새로 낸 (권고, 규칙 id). 알림과 개입 로그의 대상

    @property
    def issued(self) -> Recommendation | None:
        return self.new[0][0] if self.new else None

    @property
    def issued_rule_id(self) -> str | None:
        return self.new[0][1] if self.new else None


def _no_penalty(action: str) -> float:
    return 1.0


@dataclass
class Recommender:
    cfg: ContextConfig
    # 연속으로 무시된 권고의 쿨다운 배율 (개입 로그가 정한다)
    cooldown_multiplier: Callable[[str], float] = _no_penalty
    _current: Recommendation | None = field(default=None, repr=False)
    _current_rule: Rule | None = field(default=None, repr=False)
    _last_by_action: dict[str, datetime] = field(default_factory=dict, repr=False)
    _last_any: datetime | None = field(default=None, repr=False)
    _separate_shown: dict[str, tuple[Rule, Recommendation]] = field(default_factory=dict, repr=False)
    _mode: str = field(default=COMBINED, repr=False)
    # 행동별로 마지막 권고를 낼 때의 이슈 심각도와 CO2 (상황이 더 나빠졌는지 보려고). 메모리에만 둔다
    _issued_snapshot: dict[str, tuple[dict[IssueType, int], int | None]] = field(default_factory=dict, repr=False)
    _snoozed: dict[str, datetime] = field(default_factory=dict, repr=False)  # 규칙 id → 다시 낼 수 있는 시각

    def step(self, sit: Situation, mode: str = COMBINED) -> StepResult:
        if mode != self._mode:
            # 방식을 바꾸면 화면에 남은 권고를 비우고 새로 판단한다 (쿨다운 기록은 유지)
            self._current, self._current_rule, self._separate_shown = None, None, {}
            self._mode = mode
        issues = build_issues(sit, self.cfg.issues)
        self._prune_snoozed(issues, sit)
        if sit.hold:
            return StepResult(issues, None)
        if mode == SEPARATE:
            return self._step_separate(issues, sit)

        match = first_matching_rule(issues, sit, self.cfg.rules)
        if match is None:
            self._current, self._current_rule = None, None
            return StepResult(issues, None)

        if self._can_issue(match.rule, sit.now, escalated=self._escalated(match, sit)):
            rec = self._issue(match, sit, separate=True)
            self._current, self._current_rule = rec, match.rule
            return StepResult(issues, rec, ((rec, match.rule.id),))

        # 새로 낼 수 없으면, 이미 낸 권고가 아직 유효할 때만 계속 보여준다
        if self._current_rule and rule_matches(self._current_rule, issues, sit):
            return StepResult(issues, self._current)
        if self._current and self._current.action == match.rule.action:
            return StepResult(issues, self._current)
        self._current, self._current_rule = None, None
        return StepResult(issues, None)

    def _step_separate(self, issues: list[Issue], sit: Situation) -> StepResult:
        """문제마다 따로 알린다. 같은 행동의 쿨다운은 지키지만 권고 사이 전체 간격(global cooldown)은 두지 않는다."""
        new, shown = [], {}
        for match in single_issue_matches(issues, sit, self.cfg.rules):
            rule = match.rule
            if self._can_issue(rule, sit.now, use_global=False, escalated=self._escalated(match, sit)):
                rec = self._issue(match, sit)
                new.append((rec, rule.id))
                shown[rule.id] = (rule, rec)
            elif rule.id in self._separate_shown:
                shown[rule.id] = self._separate_shown[rule.id]
        self._separate_shown = shown
        # 화면에는 가장 최근에 낸 것 하나를 보여준다
        current = max((rec for _, rec in shown.values()), key=lambda r: r.issued_at, default=None)
        return StepResult(issues, current, tuple(new))

    def _issue(self, match: Match, sit: Situation, separate: bool = False) -> Recommendation:
        """separate: 묶은 권고면 따로 알렸다면 냈을 문구들을 붙인다 ("왜?" 설명)."""
        others = []
        if separate and len(match.issues) > 1:
            others = [m.rule.message for m in single_issue_matches(list(match.issues), sit, self.cfg.rules)]
        rec = Recommendation(
            action=match.rule.action,
            message=match.rule.message,
            reasons=reasons_for(match, sit),
            issued_at=sit.now,
            cooldown_until=sit.now + self._cooldown(match.rule),
            rule_id=match.rule.id,
            separate_messages=others,
        )
        self._snoozed.pop(match.rule.id, None)
        self._last_by_action[rec.action] = sit.now
        self._last_any = sit.now
        self._issued_snapshot[rec.action] = ({i.type: SEVERITY_ORDER[i.severity] for i in match.issues}, sit.co2_ppm)
        return rec

    def _escalated(self, match: Match, sit: Situation) -> bool:
        """같은 행동을 마지막으로 냈을 때보다 상황이 나빠졌는가: 쓰인 이슈의 심각도가 올랐거나 CO2가 많이 올랐다."""
        snap = self._issued_snapshot.get(match.rule.action)
        if snap is None:
            return False
        severities, co2_before = snap
        if any(i.type in severities and SEVERITY_ORDER[i.severity] > severities[i.type] for i in match.issues):
            return True
        return (
            co2_before is not None
            and sit.co2_ppm is not None
            and sit.co2_ppm - co2_before >= self.cfg.interventions.escalate_co2_ppm
        )

    # ---------- 반응 버튼 ----------

    def _displayed(self) -> Recommendation | None:
        if self._mode == SEPARATE:
            return max((rec for _, rec in self._separate_shown.values()), key=lambda r: r.issued_at, default=None)
        return self._current

    def _hide_displayed(self) -> None:
        shown = self._displayed()
        self._current, self._current_rule = None, None
        self._separate_shown = {k: v for k, v in self._separate_shown.items() if v[1] is not shown}

    def is_displayed(self, intervention_id: int) -> bool:
        shown = self._displayed()
        return shown is not None and shown.intervention_id == intervention_id

    def done(self, now: datetime) -> None:
        """'했습니다': 지금 보이는 권고를 내린다. 같은 규칙은 쿨다운이 끝나야 다시 나온다."""
        self._hide_displayed()

    def snooze(self, rule_id: str, until: datetime) -> None:
        """'10분 뒤에': 지금 보이는 권고를 내리고, until이 지나 조건이 아직 맞으면 쿨다운과 상관없이 다시 낸다."""
        self._hide_displayed()
        self._snoozed[rule_id] = until

    def _prune_snoozed(self, issues: list[Issue], sit: Situation) -> None:
        """조건이 사라진 규칙의 미루기 기록은 지운다."""
        rules = {r.id: r for r in self.cfg.rules}
        for rule_id in list(self._snoozed):
            rule = rules.get(rule_id)
            if rule is None or rule_matches(rule, issues, sit) is None:
                del self._snoozed[rule_id]

    def restore(self, last_by_action: dict[str, datetime], last_any: datetime | None) -> None:
        """서버를 다시 켰을 때 개입 로그에서 마지막 권고 시각을 되살린다."""
        self._last_by_action = dict(last_by_action)
        self._last_any = last_any

    def _cooldown(self, rule: Rule, escalated: bool = False) -> timedelta:
        """무시가 이어지면 늘어난 배율을 쓴다. 상황이 더 나빠졌으면(escalated) 기본 쿨다운만 쓴다."""
        multiplier = 1.0 if escalated else self.cooldown_multiplier(rule.action)
        return timedelta(minutes=rule.cooldown_min * multiplier)

    def _can_issue(self, rule: Rule, now: datetime, use_global: bool = True, escalated: bool = False) -> bool:
        if rule.id in self._snoozed:
            return now >= self._snoozed[rule.id]  # 미룬 시간이 지나면 쿨다운·전체 간격과 상관없이
        last = self._last_by_action.get(rule.action)
        if last is not None and now - last < self._cooldown(rule, escalated):
            return False
        if use_global and self._last_any is not None and now - self._last_any < timedelta(minutes=self.cfg.global_cooldown_min):
            return False
        return True
