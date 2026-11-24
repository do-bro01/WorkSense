"""자세 상태 판정 (PROJECT_GUIDE.md 7장 상태 판정).

한 번의 샘플 → 나쁜 자세인가? → 나쁜 자세가 이어진 시간 → good / warning / bad

시간 조건은 샘플 개수가 아니라 captured_at 시간 차이로 센다. 가끔 켜기 모드처럼 샘플이 드물어도 같은 결과가 나온다.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from backend.app.schemas import PostureSampleIn, PostureStatus, SampleLabel


@dataclass(frozen=True)
class ClassifyRule:
    """한 번의 샘플이 나쁜 자세인지 정하는 기준.

    분류기 결과가 없을 때 쓰는 특징값 규칙은 평가에서 분류기와 비교하는 기준 방식이기도 하다.
    """

    bad_prob_threshold: float
    head_top_ratio_max: float  # 이보다 크면 머리가 화면에서 내려감 (목 빼기, 고개 숙이기, 구부정)
    head_pitch_delta_deg_max: float  # 이보다 크면 고개를 너무 숙임


@dataclass(frozen=True)
class LookingDownRule:
    """아래 보기(필기·읽기)는 나쁜 자세 시간에 넣지 않고 따로 센다 (설계 2026-11-13 6.2)."""

    caution_after_min: float = 20  # 이만큼 이어지면 권고 대상
    recover_sec: float = 30  # 다른 자세가 이만큼 이어져야 아래 보기 시간이 초기화된다 (잠깐 고개 드는 것은 무시)


BAD_KINDS = ("neck_forward",)  # 나쁜 자세 종류. 2026-11-16 slouch를 neck_forward로 합침
LOOKING_DOWN = "looking_down"


@dataclass(frozen=True)
class PostureRule:
    warning_after_sec: float  # 나쁜 자세가 이만큼 이어지면 warning
    bad_after_sec: float  # 나쁜 자세가 이만큼 이어지면 bad
    recover_sec: float  # 바른 자세가 이만큼 이어져야 나쁜 자세 시간이 초기화된다
    max_gap_sec: float  # 샘플 사이가 이보다 벌어지면 처음부터 다시 센다
    absent_after_sec: float  # 사람 없음이 이만큼 이어져야 자리 비움으로 본다 (한두 프레임 놓침은 무시)
    classify: ClassifyRule
    looking_down: LookingDownRule = LookingDownRule()


def is_bad_sample(sample: PostureSampleIn, rule: ClassifyRule) -> bool | None:
    """우선순위: 분류기 label → bad_prob → 특징값 규칙. 사람이 없거나 멈춘 샘플은 None."""
    if sample.status is not PostureStatus.ok or sample.features is None:
        return None
    if sample.label is not None:
        return sample.label is SampleLabel.bad
    if sample.bad_prob is not None:
        return sample.bad_prob >= rule.bad_prob_threshold
    f = sample.features
    # 얼굴 값만 쓴다. 화면에 다가가기(face_scale 증가, 이마는 올라감)는 나쁜 자세로 보지 않는다 (M1 실험)
    return f.head_top_ratio > rule.head_top_ratio_max or f.head_pitch_delta_deg > rule.head_pitch_delta_deg_max


@dataclass
class PostureTracker:
    rule: PostureRule
    state: str = "unknown"
    since: datetime | None = None  # 현재 상태가 된 시각
    last_at: datetime | None = None
    _bad_since: datetime | None = field(default=None, repr=False)  # 이어지고 있는 나쁜 자세의 시작
    _good_since: datetime | None = field(default=None, repr=False)  # 나쁜 자세 중 바른 자세가 시작된 시각
    _last_bad: bool | None = field(default=None, repr=False)
    _absent_since: datetime | None = field(default=None, repr=False)  # 사람 없음이 시작된 시각
    kind: str | None = None  # 마지막 ok 샘플의 자세 종류 (모델이 없으면 None)
    _bad_kinds: Counter = field(default_factory=Counter, repr=False)  # 이어지는 나쁜 자세 동안 나온 종류
    _down_since: datetime | None = field(default=None, repr=False)  # 아래 보기가 시작된 시각
    _not_down_since: datetime | None = field(default=None, repr=False)  # 아래 보기 중 다른 자세가 시작된 시각

    @property
    def bad_after_sec(self) -> float:
        """BAD가 되는 시간. 설정에서 경고 시간을 늘려도 BAD가 경고보다 먼저 오지 않게 경고의 두 배와 기준값 중 긴 쪽 (2026-11-24)."""
        return max(self.rule.bad_after_sec, 2 * self.rule.warning_after_sec)

    @property
    def bad_streak_sec(self) -> float:
        """지금 이어지고 있는 나쁜 자세의 길이(초). 바른 자세가 시작되면 멈추고, recover_sec 전에 다시 나빠지면 이어서 센다."""
        if self._bad_since is None or self.last_at is None:
            return 0.0
        end = self._good_since or self.last_at
        return max((end - self._bad_since).total_seconds(), 0.0)

    @property
    def bad_kind(self) -> str | None:
        """이어지고 있는 나쁜 자세에서 가장 많이 나온 종류 (지금은 목 빼기 하나). 모델이 없으면 None."""
        if self._bad_since is None or not self._bad_kinds:
            return None
        return self._bad_kinds.most_common(1)[0][0]

    def looking_down_minutes(self, now: datetime) -> float:
        if self._down_since is None:
            return 0.0
        return round(max((now - self._down_since).total_seconds(), 0) / 60, 1)

    def _track_looking_down(self, sample: PostureSampleIn, at: datetime) -> None:
        cls = sample.posture_class.value if sample.posture_class else None
        self.kind = cls
        if cls == LOOKING_DOWN:
            self._not_down_since = None
            if self._down_since is None:
                self._down_since = at
        elif self._down_since is not None:
            if self._not_down_since is None:
                self._not_down_since = at
            if (at - self._not_down_since).total_seconds() >= self.rule.looking_down.recover_sec:
                self._down_since = None
                self._not_down_since = None

    def update(self, sample: PostureSampleIn) -> None:
        at = sample.captured_at
        if self.last_at is not None and at <= self.last_at:
            return  # 늦게 도착한 샘플
        gap = (at - self.last_at).total_seconds() if self.last_at else None
        bad = is_bad_sample(sample, self.rule.classify)

        self.last_at = at

        if sample.status is PostureStatus.no_person:
            # 카메라가 한두 프레임 사람을 놓친 것일 수 있어, 일정 시간 이어질 때만 자리 비움으로 본다
            if self._absent_since is None:
                self._absent_since = at
            if (at - self._absent_since).total_seconds() >= self.rule.absent_after_sec:
                self._reset()
                self._set("unknown", at)
            return
        self._absent_since = None

        if bad is None:
            # 일시정지, 카메라 없음: 의도적인 신호라 바로 unknown으로 두고, 돌아오면 처음부터 센다
            self._reset()
            self._set("unknown", at)
            return
        if gap is not None and gap > self.rule.max_gap_sec:
            self._reset()  # 데이터 공백: 이전 기록으로 이어 세지 않는다

        self._last_bad = bad
        self._track_looking_down(sample, at)
        if bad:
            self._good_since = None
            if self._bad_since is None:
                self._bad_since = at
                self._bad_kinds.clear()
            if sample.posture_class and sample.posture_class.value in BAD_KINDS:
                self._bad_kinds[sample.posture_class.value] += 1
        elif self._bad_since is not None:
            if self._good_since is None:
                self._good_since = at
            if (at - self._good_since).total_seconds() >= self.rule.recover_sec:
                self._bad_since = None
                self._good_since = None
                self._bad_kinds.clear()

        self._set(self._state_from_streak(at), at)

    def _state_from_streak(self, at: datetime) -> str:
        if self._bad_since is None:
            return "good"
        elapsed = (at - self._bad_since).total_seconds()
        if elapsed >= self.bad_after_sec:
            return "bad"
        if elapsed >= self.rule.warning_after_sec:
            return "warning"
        return "good"  # 나쁜 자세가 시작됐지만 아직 기준 시간에 못 미침

    def _set(self, state: str, at: datetime) -> None:
        if state != self.state:
            self.state = state
            self.since = at

    def _reset(self) -> None:
        self._bad_since = None
        self._good_since = None
        self._last_bad = None
        self._bad_kinds.clear()
        self._down_since = None
        self._not_down_since = None
        self.kind = None
