"""라이브 뷰를 열어 분석을 자주 해도, 서버로 보내는 샘플 간격은 원래 모드대로 지킨다 (설계 4.2)."""

from posture.calibration_job import SendThrottle


def test_throttle_period():
    t = SendThrottle(0.5)
    assert t.ready(0.0)
    assert not t.ready(0.3)
    assert t.ready(0.5)
    assert not t.ready(0.9)
    assert t.ready(1.0)


def test_throttle_change_period():
    t = SendThrottle(0.5)
    assert t.ready(0.0)
    t.period = 10.0
    assert not t.ready(5.0)
    assert t.ready(10.0)
