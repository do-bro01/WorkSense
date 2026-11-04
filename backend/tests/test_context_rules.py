"""Context Engine (PROJECT_GUIDE.md 8장): 활성 문제 목록 → 권고 1개 → 알림 제어."""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.context import (
    Recommender,
    Situation,
    build_issues,
    co2_trend,
    first_matching_rule,
)
from backend.app.config import load_context_config

T0 = datetime(2026, 10, 28, 5, 0, tzinfo=timezone.utc)
CFG = load_context_config()


def situation(minutes=0.0, **kw) -> Situation:
    base = dict(
        now=T0 + timedelta(minutes=minutes),
        session_active=True,
        on_break=False,
        paused=False,
        work_minutes=60,
        sitting_minutes=30,  # 주의 기준(50분) 아래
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
    )
    return Situation(**(base | kw))


def ago(sit: Situation, minutes: float) -> datetime:
    return sit.now - timedelta(minutes=minutes)


# ---------- 활성 문제 목록 ----------


def test_no_issues_when_everything_is_fine():
    assert build_issues(situation(), CFG.issues) == []


def test_issues_cover_each_signal():
    sit = situation(
        posture_state="bad",
        co2_state="ventilate",
        co2_trend="worsening",
        temperature_state="high",
        light_state="dark",
        sitting_minutes=110,
    )
    sit.posture_since = ago(sit, 18)
    sit.co2_since = ago(sit, 20)
    issues = {i.type.value: i for i in build_issues(sit, CFG.issues)}
    assert issues["posture"].severity.value == "bad"
    assert issues["posture"].since_min == 18
    assert issues["co2"].severity.value == "warning"
    assert issues["co2"].trend.value == "worsening"
    assert issues["temperature"].state == "high"
    assert issues["light"].state == "dark"
    assert issues["sitting"].severity.value == "warning"
    assert issues["sitting"].since_min == 110


def test_sitting_caution_and_warning_levels():
    assert build_issues(situation(sitting_minutes=40), CFG.issues) == []
    caution = build_issues(situation(sitting_minutes=55), CFG.issues)
    assert caution[0].severity.value == "caution"


def test_no_sitting_issue_on_break():
    assert build_issues(situation(sitting_minutes=0, on_break=True), CFG.issues) == []


# ---------- CO2 추세 ----------


def test_co2_trend():
    rising = [(T0 + timedelta(minutes=m), 800 + 10 * m) for m in range(0, 11)]
    assert co2_trend(rising, T0 + timedelta(minutes=10), window_min=10, threshold=3) == "worsening"
    flat = [(T0 + timedelta(minutes=m), 800 + (m % 2)) for m in range(0, 11)]
    assert co2_trend(flat, T0 + timedelta(minutes=10), window_min=10, threshold=3) == "steady"
    falling = [(T0 + timedelta(minutes=m), 1200 - 20 * m) for m in range(0, 11)]
    assert co2_trend(falling, T0 + timedelta(minutes=10), window_min=10, threshold=3) == "improving"


def test_co2_trend_needs_enough_data():
    few = [(T0, 800), (T0 + timedelta(minutes=1), 900)]
    assert co2_trend(few, T0 + timedelta(minutes=10), window_min=10, threshold=3) == "steady"


# ---------- 규칙 선택 ----------


def rule_for(sit: Situation):
    match = first_matching_rule(build_issues(sit, CFG.issues), sit, CFG.rules)
    return match.rule.action if match else None


def test_posture_plus_co2_becomes_one_action():
    sit = situation(posture_state="warning", co2_state="ventilate")
    sit.posture_since, sit.co2_since = ago(sit, 5), ago(sit, 20)
    assert rule_for(sit) == "take_break_and_ventilate"


def test_posture_plus_rising_co2_also_counts():
    sit = situation(posture_state="warning", co2_state="caution", co2_trend="worsening")
    sit.posture_since, sit.co2_since = ago(sit, 5), ago(sit, 5)
    assert rule_for(sit) == "take_break_and_ventilate"


def test_long_bad_posture_and_long_sitting_means_break_not_posture():
    sit = situation(posture_state="bad", sitting_minutes=110)
    sit.posture_since = ago(sit, 13)
    assert rule_for(sit) == "take_break"


def test_bad_posture_alone_means_fix_posture():
    sit = situation(posture_state="warning")
    sit.posture_since = ago(sit, 2)
    assert rule_for(sit) == "fix_posture"


def test_posture_rule_waits_for_first_20_minutes_of_work():
    sit = situation(posture_state="warning", work_minutes=10, sitting_minutes=10)
    sit.posture_since = ago(sit, 2)
    assert rule_for(sit) is None


def test_co2_alone_means_ventilate():
    sit = situation(co2_state="ventilate")
    sit.co2_since = ago(sit, 5)
    assert rule_for(sit) == "ventilate"


def test_state_specific_rules():
    assert rule_for(situation(light_state="dark")) == "turn_on_light"
    assert rule_for(situation(temperature_state="low")) == "warm_up"
    assert rule_for(situation(humidity_state="high")) == "lower_humidity"


# ---------- 알림 제어 ----------


def bad_air_and_posture(minutes: float) -> Situation:
    sit = situation(minutes, posture_state="warning", co2_state="ventilate", co2_ppm=1450)
    sit.posture_since, sit.co2_since = ago(sit, 5), ago(sit, 20)
    return sit


def test_first_match_is_issued_with_reasons():
    rec = Recommender(CFG)
    out = rec.step(bad_air_and_posture(0))
    assert out.issued is not None
    assert out.current.action == "take_break_and_ventilate"
    assert out.current.cooldown_until == T0 + timedelta(minutes=30)
    assert any("CO2 1,450ppm" in r for r in out.current.reasons)
    assert any("자세" in r for r in out.current.reasons)


def test_same_recommendation_is_shown_but_not_issued_again_during_cooldown():
    rec = Recommender(CFG)
    rec.step(bad_air_and_posture(0))
    out = rec.step(bad_air_and_posture(5))
    assert out.issued is None
    assert out.current.action == "take_break_and_ventilate"


def test_issued_again_after_cooldown_if_still_true():
    rec = Recommender(CFG)
    rec.step(bad_air_and_posture(0))
    out = rec.step(bad_air_and_posture(31))
    assert out.issued is not None


def test_recommendation_disappears_when_resolved():
    rec = Recommender(CFG)
    rec.step(bad_air_and_posture(0))
    out = rec.step(situation(1))
    assert out.current is None


def test_global_cooldown_blocks_a_different_action():
    rec = Recommender(CFG)
    sit = situation(0, light_state="dark")
    assert rec.step(sit).issued.action == "turn_on_light"
    sit2 = situation(3, co2_state="ventilate")
    sit2.co2_since = ago(sit2, 5)
    out = rec.step(sit2)
    assert out.issued is None, "10분 안에는 다른 권고도 새로 내지 않는다"
    sit3 = situation(11, co2_state="ventilate")
    sit3.co2_since = ago(sit3, 13)
    assert rec.step(sit3).issued.action == "ventilate"


def test_hold_while_away_on_break_or_paused_then_issue_on_return():
    rec = Recommender(CFG)
    for kw in ({"session_active": False}, {"on_break": True}, {"paused": True}):
        sit = situation(0, co2_state="ventilate", **kw)
        sit.co2_since = ago(sit, 5)
        out = rec.step(sit)
        assert out.issued is None and out.current is None, kw
    back = situation(1, co2_state="ventilate")
    back.co2_since = ago(back, 6)
    assert rec.step(back).issued.action == "ventilate", "돌아오면 바로 한 번 안내한다"


def test_co2_trend_sees_ventilation_as_improving():
    # 10분 동안 오르다가 마지막 1분 사이 환기로 크게 떨어짐 → 상승 중이라고 하면 안 된다
    points = [(T0 + timedelta(minutes=m), 800 + 60 * m) for m in range(0, 10)]
    points += [(T0 + timedelta(minutes=9.5), 1100), (T0 + timedelta(minutes=10), 700)]
    assert co2_trend(points, T0 + timedelta(minutes=10), window_min=10, threshold=3) == "improving"


def test_co2_trend_not_worsening_if_recently_flat_or_falling():
    points = [(T0 + timedelta(minutes=m), 800 + 30 * m) for m in range(0, 8)]
    points += [(T0 + timedelta(minutes=m), 1010 - 2 * (m - 8)) for m in (8, 8.5, 9, 9.5, 10)]
    assert co2_trend(points, T0 + timedelta(minutes=10), window_min=10, threshold=3) != "worsening"


# ---------- 따로 알림 모드 (평가 비교용, PROJECT_GUIDE.md 11장) ----------


def test_combined_mode_gives_one_action_for_two_issues():
    result = Recommender(CFG).step(situation(posture_state="warning", co2_state="ventilate"))
    assert [rec.action for rec, _ in result.new] == ["take_break_and_ventilate"]


def test_separate_mode_alerts_each_issue_with_its_own_rule():
    result = Recommender(CFG).step(situation(posture_state="warning", co2_state="ventilate"), mode="separate")
    assert sorted(rec.action for rec, _ in result.new) == ["fix_posture", "ventilate"]
    assert result.current is not None


def test_separate_mode_skips_global_cooldown_but_keeps_per_action_cooldown():
    rec = Recommender(CFG)
    first = rec.step(situation(co2_state="ventilate"), mode="separate")
    assert [r.action for r, _ in first.new] == ["ventilate"]
    # 1분 뒤 자세 문제가 생기면 바로 알린다 (묶은 모드라면 권고 사이 10분 간격 때문에 기다린다)
    later = rec.step(situation(minutes=1, co2_state="ventilate", posture_state="warning"), mode="separate")
    assert [r.action for r, _ in later.new] == ["fix_posture"], "환기는 아직 쿨다운 중"


def test_separate_mode_still_holds_while_paused():
    result = Recommender(CFG).step(situation(posture_state="warning", co2_state="ventilate", paused=True), mode="separate")
    assert result.new == ()
