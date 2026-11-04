"""작업 세션 판정 (PROJECT_GUIDE.md 3장 P0-6, 8장).

사람이 감지되면 세션 시작, 짧은 자리 비움은 작업 시간에 포함, 2분 이상이면 휴식, 30분 이상이면 종료.
"""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.session import SessionRule, SessionTracker
from backend.app.schemas import PostureSampleIn

T0 = datetime(2026, 10, 28, 5, 0, tzinfo=timezone.utc)
RULE = SessionRule(break_after_sec=120, end_after_sec=1800, max_gap_sec=90)


def s(sec: float, kind: str = "ok") -> PostureSampleIn:
    base = {"captured_at": T0 + timedelta(seconds=sec), "camera_mode": "continuous"}
    if kind == "ok":
        base |= {"status": "ok", "features": {"face_scale_ratio": 1.0, "head_top_ratio": 1.0, "head_pitch_delta_deg": 0}}
    elif kind == "paused":
        base |= {"status": "paused", "pause_reason": "meeting"}
    else:
        base |= {"status": kind}
    return PostureSampleIn.model_validate(base)


def feed(tr: SessionTracker, samples, state="good", bad=False):
    finished = []
    for x in samples:
        done = tr.update(x, posture_state=state, is_bad=bad if x.status.value == "ok" else None)
        if done:
            finished.append(done)
    return finished


def present(a, b, step=5):
    return [s(t) for t in range(a, b, step)]


def absent(a, b, step=5):
    return [s(t, "no_person") for t in range(a, b, step)]


def minutes(sec):
    return sec / 60


def test_no_session_before_anyone_is_seen():
    tr = SessionTracker(RULE)
    assert tr.active is None
    feed(tr, absent(0, 60))
    assert tr.active is None


def test_first_present_sample_starts_session():
    tr = SessionTracker(RULE)
    feed(tr, present(10, 20))
    assert tr.active.started_at == T0 + timedelta(seconds=10)


def test_work_and_sitting_time_grow_while_present():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 601))  # 0~600초
    v = tr.view(T0 + timedelta(seconds=600))
    assert v.work_minutes == 10
    assert v.sitting_minutes == 10
    assert v.break_count == 0
    assert v.on_break is False


def test_short_absence_counts_as_work():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 300) + absent(300, 360) + present(360, 601))  # 1분 비움
    v = tr.view(T0 + timedelta(seconds=600))
    assert v.work_minutes == 10
    assert v.sitting_minutes == 10
    assert v.break_count == 0


def test_absence_over_break_time_is_a_break():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + absent(600, 900) + present(900, 1201))  # 5분 휴식
    v = tr.view(T0 + timedelta(seconds=1200))
    assert v.break_count == 1
    assert v.work_minutes == 15  # 20분 중 휴식 5분 제외
    assert v.sitting_minutes == 5  # 휴식이 끝난 뒤부터 다시 센다


def test_on_break_while_still_away():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + absent(600, 800))
    v = tr.view(T0 + timedelta(seconds=800))
    assert v.on_break is True
    assert v.sitting_minutes == 0
    assert v.work_minutes == 10


def test_meeting_pause_counts_as_present():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 300) + [s(t, "paused") for t in range(300, 601, 5)])
    v = tr.view(T0 + timedelta(seconds=600))
    assert v.work_minutes == 10
    assert v.break_count == 0


def test_long_absence_ends_session_and_returns_stats():
    tr = SessionTracker(RULE)
    finished = feed(tr, present(0, 1201) + absent(1205, 1205 + 1810, 30))
    assert len(finished) == 1
    done = finished[0]
    assert done.started_at == T0
    assert done.ended_at == T0 + timedelta(seconds=1200)  # 마지막으로 자리에 있던 시각
    assert done.work_minutes == 20
    assert tr.active is None


def test_returning_after_end_starts_new_session():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + absent(605, 605 + 1810, 30))
    feed(tr, present(3000, 3060))
    assert tr.active.started_at == T0 + timedelta(seconds=3000)


def test_gap_without_samples_is_treated_as_absence():
    # 노트북 잠자기 등으로 샘플이 끊긴 시간은 자리 비움으로 본다.
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + present(900, 1201))  # 595초 다음 샘플이 900초
    v = tr.view(T0 + timedelta(seconds=1200))
    assert v.break_count == 1
    # 자리 비움은 마지막 샘플(595초)부터로 본다: 20분 - 305초 = 14.9분
    assert v.work_minutes == 14.9


def test_idle_session_is_closed_when_checked_later():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 601))
    done = tr.close_if_idle(T0 + timedelta(seconds=600 + 1801))
    assert done is not None and done.work_minutes == 10
    assert tr.active is None


def test_posture_state_minutes_accumulate_in_session():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 120), state="good")
    feed(tr, present(120, 240), state="warning")
    feed(tr, present(240, 361), state="bad", bad=True)
    v = tr.view(T0 + timedelta(seconds=360))
    assert v.warning_posture_minutes == 2
    assert v.bad_posture_minutes == 2
    # 한 번의 분류 기준 나쁜 자세 시간 (240~360초)
    assert v.bad_sample_minutes == 2
