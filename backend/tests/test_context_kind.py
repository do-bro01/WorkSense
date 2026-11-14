"""자세 종류별 권고와 오래 아래 보기 권고 (설계 2026-11-13 6.3)."""

from backend.app.analysis.context import Recommender, build_issues, first_matching_rule, reasons_for
from backend.app.analysis.intervention import Baseline, PendingIntervention, judge
from backend.app.schemas import IssueType
from backend.tests.test_context_rules import CFG, ago, situation

NECK_MSG = "목이 화면 쪽으로 나와 있습니다. 턱을 당기고 어깨를 펴 주세요."
SLOUCH_MSG = "상체가 앞으로 숙여져 있습니다. 의자 깊이 앉아 등을 펴 주세요."
LOOK_UP_MSG = "고개를 오래 숙이고 있었습니다. 자료를 눈높이로 올리고 목을 한 번 풀어 주세요."


def posture(kind, **kw):
    sit = situation(posture_state="warning", posture_kind=kind, **kw)
    sit.posture_since = ago(sit, 3)
    return sit


def match(sit):
    return first_matching_rule(build_issues(sit, CFG.issues), sit, CFG.rules)


def test_posture_issue_state_is_kind():
    [issue] = build_issues(posture("slouch"), CFG.issues)
    assert issue.type is IssueType.posture and issue.state == "slouch"


def test_neck_kind_gets_neck_message():
    m = match(posture("neck_forward"))
    assert m.rule.id == "fix_posture_neck" and m.rule.message == NECK_MSG and m.rule.action == "fix_posture"


def test_slouch_kind_gets_slouch_message():
    m = match(posture("slouch"))
    assert m.rule.id == "fix_posture_slouch" and m.rule.message == SLOUCH_MSG


def test_unknown_kind_falls_back_to_fix_posture():
    assert match(posture(None)).rule.id == "fix_posture"


def test_combined_rule_still_wins_with_kind():
    m = match(posture("neck_forward", co2_state="ventilate", co2_ppm=1500))
    assert m.rule.id == "break_and_ventilate"


def test_looking_down_issue_after_20min():
    assert not [i for i in build_issues(situation(looking_down_minutes=19.9), CFG.issues) if i.type is IssueType.looking_down]
    [issue] = [i for i in build_issues(situation(looking_down_minutes=20), CFG.issues) if i.type is IssueType.looking_down]
    assert issue.severity.value == "caution" and issue.since_min == 20


def test_looking_down_threshold_from_situation():
    sit = situation(looking_down_minutes=10, looking_down_caution_min=10)
    assert any(i.type is IssueType.looking_down for i in build_issues(sit, CFG.issues))


def test_look_up_rule():
    m = match(situation(looking_down_minutes=24))
    assert m.rule.id == "look_up" and m.rule.message == LOOK_UP_MSG and m.rule.action == "look_up"


def test_look_up_not_during_break_or_absence():
    assert match(situation(looking_down_minutes=24, on_break=True)) is None
    assert not build_issues(situation(looking_down_minutes=24, session_active=False), CFG.issues)


def test_reason_text_by_kind():
    sit = posture("neck_forward")
    assert reasons_for(match(sit), sit) == ["목 빼기 3분 지속"]
    sit = posture("slouch")
    assert reasons_for(match(sit), sit) == ["상체 숙이기 3분 지속"]
    sit = situation(looking_down_minutes=24)
    assert reasons_for(match(sit), sit) == ["아래 보기 24분 지속"]


def test_recommender_issues_kind_message():
    rec = Recommender(CFG).step(posture("slouch")).current
    assert rec.message == SLOUCH_MSG


def test_look_up_followed_when_reset():
    sit = situation(looking_down_minutes=24)
    p = PendingIntervention(1, "look_up", sit.now, Baseline(break_count=0, co2_ppm=700))
    assert judge(p, situation(1, looking_down_minutes=25), CFG.interventions) == "pending"
    assert judge(p, situation(2, looking_down_minutes=0), CFG.interventions) == "followed"
