"""휴식 버튼 (이슈 #24, 설계 2026-11-13 6.6).

휴식(paused/break) 샘플은 화면 잠금처럼 자리 비움으로 센다. 회의 모드는 지금처럼 자리에 있는 것으로 본다.
"""

from backend.app.analysis.session import SessionTracker
from backend.app.schemas import ControlIn, PostureSampleIn
from backend.tests.test_session_rules import RULE, T0, feed, present, s
from datetime import timedelta


def paused(a, b, reason, step=5):
    return [
        PostureSampleIn.model_validate(
            {"captured_at": T0 + timedelta(seconds=t), "camera_mode": "continuous", "status": "paused", "pause_reason": reason}
        )
        for t in range(a, b, step)
    ]


def test_break_sample_is_absent():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + paused(600, 800, "break") + present(800, 900))
    view = tr.view(T0 + timedelta(seconds=900))
    assert view.break_count == 1
    assert view.sitting_minutes < 2  # 휴식 뒤 연속 착석이 처음부터


def test_break_is_on_break_while_away():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + paused(600, 800, "break"))
    assert tr.view(T0 + timedelta(seconds=800)).on_break


def test_meeting_is_still_present():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + paused(600, 800, "meeting") + present(800, 900))
    view = tr.view(T0 + timedelta(seconds=900))
    assert view.break_count == 0
    assert view.sitting_minutes >= 14


def test_short_break_is_not_counted():
    tr = SessionTracker(RULE)
    feed(tr, present(0, 600) + paused(600, 660, "break") + present(660, 700))
    assert tr.view(T0 + timedelta(seconds=700)).break_count == 0


def test_control_accepts_break():
    assert ControlIn(paused=True, pause_reason="break").pause_reason.value == "break"


def test_break_through_api(client, clock):
    from backend.tests.test_api import GOOD_F, post_posture

    post_posture(client, clock, GOOD_F)
    res = client.post("/api/control", json={"paused": True, "pause_reason": "break"})
    assert res.status_code == 200 and res.json()["pause_reason"] == "break"
    mode = client.get("/api/context/current").json()["mode"]
    assert mode["paused"] and mode["pause_reason"] == "break" and mode["controlled"]


assert s  # 같은 샘플 도우미를 쓴다
