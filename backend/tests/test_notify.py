"""데스크톱 알림 (PROJECT_GUIDE.md 2장, 10장)."""

import sys
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.app import notify
from backend.app.main import create_app
from backend.app.schemas import Recommendation
from backend.tests.test_api import GOOD_F, post_posture, sensor
from backend.tests.test_control import bad_minutes


def rec(**kw) -> Recommendation:
    base = {
        "action": "take_break_and_ventilate",
        "message": "지금 일어나서 창문을 열고 5분 쉬세요.",
        "reasons": ["나쁜 자세 5분", "CO2 1700ppm"],
        "issued_at": datetime(2026, 11, 4, 5, 0, tzinfo=timezone.utc),
    }
    return Recommendation(**(base | kw))


def test_notification_text_has_message_and_reasons():
    title, body = notify.notification_text(rec())
    assert title == "WorkSense"
    assert body == "지금 일어나서 창문을 열고 5분 쉬세요.\n나쁜 자세 5분 · CO2 1700ppm"


def test_notification_text_without_reasons():
    assert notify.notification_text(rec(reasons=[]))[1] == "지금 일어나서 창문을 열고 5분 쉬세요."


def test_macos_passes_text_as_arguments_not_script(monkeypatch):
    # 문구에 따옴표가 있어도 AppleScript가 깨지지 않도록 문자열은 인자로 넘긴다
    calls = []
    monkeypatch.setattr(notify.subprocess, "run", lambda args, **kw: calls.append(args))
    notify._send_macos("WorkSense", 'say "hi"')
    args = calls[0]
    assert args[0] == "osascript"
    assert args[-2:] == ["WorkSense", 'say "hi"']
    assert all('say "hi"' not in a for a in args[:-1])


def test_os_sender_picks_by_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert notify.os_sender() is notify._send_macos
    monkeypatch.setattr(sys, "platform", "win32")
    assert notify.os_sender() is notify._send_windows
    monkeypatch.setattr(sys, "platform", "linux")
    assert notify.os_sender() is notify._send_log


def test_notifications_are_off_unless_env_turns_them_on(monkeypatch):
    monkeypatch.delenv("WORKSENSE_NOTIFY", raising=False)
    assert notify.sender_from_env() is None
    monkeypatch.setenv("WORKSENSE_NOTIFY", "0")
    assert notify.sender_from_env() is None
    monkeypatch.setenv("WORKSENSE_NOTIFY", "1")
    assert callable(notify.sender_from_env())


def test_background_sender_swallows_errors():
    def broken(title, body):
        raise RuntimeError("알림 센터 없음")

    thread = notify.in_background(broken)("WorkSense", "본문")
    thread.join(timeout=5)
    assert not thread.is_alive()


def notified_app(db_path, clock):
    sent: list[tuple[str, str]] = []
    client = TestClient(create_app(db_path=db_path, clock=clock, notify=lambda t, b: sent.append((t, b))))
    return client, sent


def test_new_recommendation_sends_one_notification(db_path, clock):
    client, sent = notified_app(db_path, clock)
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    bad_minutes(client, clock, 5)
    assert len(sent) == 1
    assert sent[0][1].startswith("지금 일어나서 창문을 열고 5분 쉬세요.")
    # 같은 권고가 화면에 계속 보이는 동안(쿨다운) 알림을 반복하지 않는다
    bad_minutes(client, clock, 5)
    assert len(sent) == 1


def test_no_notification_while_paused(db_path, clock):
    client, sent = notified_app(db_path, clock)
    client.post("/api/control", json={"paused": True, "pause_reason": "meeting"})
    client.post("/api/sensors", json=sensor(co2=700))
    post_posture(client, clock, GOOD_F)
    bad_minutes(client, clock, 5)
    assert sent == []
