"""무시가 이어진 뒤 상황이 더 나빠지면 다시 알리기, 환기 권고 '따름' 판정 보완 (설계 2026-11-13 6.4, 6.5).

11/11 발표 준비 중 나온 질문에서 정했다 (이슈로 기록하지 못했던 두 가지).
"""

from backend.app.analysis.context import Recommender
from backend.app.analysis.intervention import Baseline, PendingIntervention, judge
from backend.tests.test_context_rules import CFG, situation


def penalized() -> Recommender:
    """모든 권고가 무시가 이어져 쿨다운 4배인 상태."""
    return Recommender(CFG, cooldown_multiplier=lambda action: 4.0)


def ventilate(minutes, ppm, **kw):
    return situation(minutes, co2_state="ventilate", co2_ppm=ppm, **kw)


def test_config_has_escalate_co2():
    assert CFG.interventions.escalate_co2_ppm == 500


def test_multiplier_blocks_without_escalation():
    r = penalized()
    assert r.step(ventilate(0, 1500)).new
    assert not r.step(ventilate(31, 1550)).new  # 기본 30분은 지났지만 4배(120분) 안


def test_escalation_ignores_multiplier_when_severity_rises():
    r = penalized()
    assert r.step(situation(0, posture_state="warning")).new
    sit = situation(31, posture_state="bad")
    [(rec, rule_id)] = r.step(sit).new  # fix_posture 기본 15분이 지났고, warning → bad로 나빠짐
    assert rec.action == "fix_posture"


def test_escalation_by_co2_rise():
    r = penalized()
    r.step(ventilate(0, 1500))
    assert not r.step(ventilate(31, 1900)).new  # +400
    assert r.step(ventilate(32, 2000)).new  # +500


def test_escalation_still_needs_base_cooldown():
    r = penalized()
    r.step(ventilate(0, 1500))
    assert not r.step(ventilate(20, 2100)).new  # 기본 쿨다운 30분 전


def test_escalation_keeps_global_cooldown():
    r = penalized()
    r.step(ventilate(0, 1500))
    assert r.step(situation(26, light_state="dark")).new  # 다른 권고
    assert not r.step(ventilate(31, 2100, light_state="dark")).new  # 전체 간격 10분 안


def test_escalation_compares_to_last_issue():
    r = penalized()
    r.step(ventilate(0, 1500))
    r.step(ventilate(32, 2000))  # 다시 냄 (기준 2000으로 바뀜)
    assert not r.step(ventilate(64, 2300)).new  # 2000 대비 +300


pending = PendingIntervention(1, "take_break_and_ventilate", situation().now, Baseline(break_count=0, co2_ppm=1500))


def test_break_and_ventilate_followed_by_co2_drop_and_good_posture():
    assert judge(pending, situation(3, co2_ppm=1390, posture_state="good"), CFG.interventions) == "followed"


def test_break_and_ventilate_co2_drop_alone_is_pending():
    assert judge(pending, situation(3, co2_ppm=1390, posture_state="warning"), CFG.interventions) == "pending"


def test_break_and_ventilate_small_drop_is_pending():
    assert judge(pending, situation(3, co2_ppm=1450, posture_state="good"), CFG.interventions) == "pending"


def test_break_and_ventilate_still_followed_by_break():
    assert judge(pending, situation(3, co2_ppm=1500, on_break=True), CFG.interventions) == "followed"
