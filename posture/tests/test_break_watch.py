"""휴식 중 사람 확인으로 휴식을 끝내기 (이슈 #24, 설계 4.6).

휴식을 누른 사람이 자리를 떠났다가(사람 없음) 돌아와 연속 2번 보이면 휴식이 끝난다.
자리를 떠나지 않고 쉬는 경우(계속 보임)는 자동으로 끝내지 않는다.
"""

from posture.break_watch import BreakWatch
from posture.modes import pause_reason


def feed(*seen):
    w = BreakWatch()
    return [w.see(x) for x in seen]


def test_break_watch_needs_absence_first():
    assert feed(True, True, True) == [False, False, False]


def test_break_ends_after_return_twice():
    assert feed(True, False, True, True) == [False, False, False, True]


def test_single_return_glimpse_is_not_enough():
    assert feed(False, True, False, True) == [False, False, False, False]


def test_pause_reason_break():
    assert pause_reason({"paused": True, "pause_reason": "break"}) == "break"
