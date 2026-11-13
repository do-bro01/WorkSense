"""개입 로그: 권고를 따랐는지 자동 판단, 연속 무시 시 쿨다운 늘리기 (PROJECT_GUIDE.md 8장)."""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.context import Recommender, Situation
from backend.app.analysis.intervention import Baseline, IgnorePenalty, PendingIntervention, judge
from backend.app.config import load_context_config

T0 = datetime(2026, 10, 28, 5, 0, tzinfo=timezone.utc)
CFG = load_context_config()
ICFG = CFG.interventions


def situation(minutes=0.0, **kw) -> Situation:
    base = dict(
        now=T0 + timedelta(minutes=minutes),
        session_active=True,
        on_break=False,
        paused=False,
        work_minutes=60,
        sitting_minutes=30,
        posture_state="good",
        posture_since=None,
        co2_ppm=700,
        co2_state="normal",
        co2_since=None,
        co2_trend="steady",
        temperature_c=23.0,
        temperature_state="ok",
        humidity_pct=45.0,
        humidity_state="ok",
        illuminance_lux=400.0,
        light_state="ok",
        break_count=0,
    )
    return Situation(**(base | kw))


def pending(action: str, co2=None, breaks=0) -> PendingIntervention:
    return PendingIntervention(id=1, action=action, issued_at=T0, baseline=Baseline(break_count=breaks, co2_ppm=co2))


# ---------- 따랐는지 판단 ----------


def test_break_is_followed_when_a_break_starts():
    p = pending("take_break_and_ventilate", co2=1450)
    assert judge(p, situation(3, on_break=True), ICFG) == "followed"
    assert judge(p, situation(6, break_count=1), ICFG) == "followed"
    # CO2가 그대로면 휴식만 따름으로 본다 (CO2가 떨어지고 자세가 좋아진 경우는 test_escalation.py)
    assert judge(p, situation(3, co2_ppm=1450), ICFG) == "pending"


def test_ventilate_followed_by_co2_drop_or_leaving_ventilate_state():
    p = pending("ventilate", co2=1500)
    assert judge(p, situation(4, co2_ppm=1390, co2_state="ventilate"), ICFG) == "followed"
    assert judge(p, situation(4, co2_ppm=1480, co2_state="caution"), ICFG) == "followed"
    assert judge(p, situation(4, co2_ppm=1480, co2_state="ventilate"), ICFG) == "pending"


def test_posture_followed_when_back_to_good():
    p = pending("fix_posture")
    assert judge(p, situation(2, posture_state="good"), ICFG) == "followed"
    assert judge(p, situation(2, posture_state="warning"), ICFG) == "pending"
    assert judge(p, situation(2, posture_state="unknown"), ICFG) == "pending", "자리를 떠난 건 자세를 고친 게 아니다"


def test_environment_actions_followed_when_state_is_ok():
    assert judge(pending("turn_on_light"), situation(1, light_state="ok"), ICFG) == "followed"
    assert judge(pending("cool_down"), situation(1, temperature_state="high"), ICFG) == "pending"
    assert judge(pending("raise_humidity"), situation(1, humidity_state="ok"), ICFG) == "followed"


def test_ignored_after_window_without_change():
    p = pending("fix_posture")
    assert judge(p, situation(9.9, posture_state="warning"), ICFG) == "pending"
    assert judge(p, situation(10, posture_state="warning"), ICFG) == "ignored"


# ---------- 연속 무시하면 쿨다운 늘리기 ----------


def test_multiplier_grows_after_ignore_streak_and_resets_when_followed():
    pen = IgnorePenalty(ICFG)
    assert pen.multiplier("ventilate") == 1
    pen.record("ventilate", "ignored")
    assert pen.multiplier("ventilate") == 1, "한 번 무시는 그대로"
    pen.record("ventilate", "ignored")
    assert pen.multiplier("ventilate") == 2
    pen.record("ventilate", "ignored")
    assert pen.multiplier("ventilate") == 4
    pen.record("ventilate", "ignored")
    assert pen.multiplier("ventilate") == 4, "최대 4배"
    assert pen.multiplier("fix_posture") == 1, "다른 권고에는 영향이 없다"
    pen.record("ventilate", "followed")
    assert pen.multiplier("ventilate") == 1


def test_recommender_uses_longer_cooldown_for_ignored_action():
    pen = IgnorePenalty(ICFG)
    pen.record("ventilate", "ignored")
    pen.record("ventilate", "ignored")
    rec = Recommender(CFG, cooldown_multiplier=pen.multiplier)

    def bad_air(minutes):
        sit = situation(minutes, co2_state="ventilate", co2_ppm=1600)
        sit.co2_since = sit.now - timedelta(minutes=5)
        return sit

    first = rec.step(bad_air(0)).issued
    assert first.cooldown_until == T0 + timedelta(minutes=60), "쿨다운 30분 × 2"
    assert rec.step(bad_air(31)).issued is None
    assert rec.step(bad_air(61)).issued is not None


def test_recommender_restores_cooldown_after_restart():
    rec = Recommender(CFG)
    rec.restore(last_by_action={"ventilate": T0}, last_any=T0)
    sit = situation(5, co2_state="ventilate", co2_ppm=1600)
    sit.co2_since = sit.now - timedelta(minutes=10)
    assert rec.step(sit).issued is None, "재시작 직후 같은 권고를 다시 내지 않는다"
