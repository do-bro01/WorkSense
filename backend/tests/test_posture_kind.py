"""나쁜 자세 종류와 아래 보기 시간 (설계 2026-11-13 6.2). 모델 결과(posture_class)가 있을 때만 쓴다."""

from datetime import timedelta

from fastapi.testclient import TestClient

from backend.app.analysis.posture import LookingDownRule, PostureRule, PostureTracker
from backend.app.main import create_app
from backend.tests.conftest import FakeClock
from backend.tests.test_posture_state import BAD_F, GOOD_F, RULE, T0, s

PROBS = {"good": 0.0, "closer": 0.0, "neck_forward": 0.0, "looking_down": 0.0}
RULE_LD = PostureRule(**{**RULE.__dict__, "looking_down": LookingDownRule(caution_after_min=20, recover_sec=30)})


def m(sec: float, cls: str, bad: bool | None = None):
    """모델 결과가 붙은 ok 샘플. bad를 안 주면 클래스로 label을 정한다."""
    bad = cls == "neck_forward" if bad is None else bad
    return s(
        sec,
        "bad" if bad else "good",
        posture_class=cls,
        class_probs=PROBS | {cls: 1.0},
        model="face_shoulder",
        label="bad" if bad else "good",
    )


def run(samples, rule=RULE_LD) -> PostureTracker:
    t = PostureTracker(rule)
    for x in samples:
        t.update(x)
    return t


def test_default_looking_down_rule():
    assert RULE.looking_down == LookingDownRule(caution_after_min=20, recover_sec=30)


def test_bad_kind_majority():
    # 규칙상 나쁜 자세지만 모델은 다가가기로 본 샘플은 종류 집계에 넣지 않는다
    t = run([m(0, "neck_forward"), m(10, "neck_forward"), m(20, "closer", bad=True), m(30, "neck_forward")])
    assert t.bad_kind == "neck_forward"
    assert t.state == "warning"


def test_bad_kind_none_without_model():
    t = run([s(0, "bad"), s(40, "bad")])
    assert t.state == "warning"
    assert t.bad_kind is None


def test_bad_kind_cleared_after_recovery():
    t = run([m(0, "neck_forward"), m(40, "neck_forward"), m(45, "good"), m(60, "good")])
    assert t.state == "good"
    assert t.bad_kind is None


def test_kind_is_last_sample_class():
    t = run([m(0, "neck_forward"), m(5, "closer")])
    assert t.kind == "closer"


def test_looking_down_not_bad():
    t = run([m(sec, "looking_down") for sec in range(0, 301, 30)])
    assert t.state == "good"
    assert t.looking_down_minutes(T0 + timedelta(seconds=300)) == 5.0


def test_looking_down_survives_short_glances_up():
    # 30초 넘게 다른 자세가 이어져야 초기화된다
    samples = [m(sec, "looking_down") for sec in range(0, 601, 30)]
    samples += [m(620, "good"), m(640, "looking_down")]
    t = run(samples)
    assert t.looking_down_minutes(T0 + timedelta(seconds=640)) > 10


def test_looking_down_resets_after_recover():
    samples = [m(sec, "looking_down") for sec in range(0, 601, 30)]
    samples += [m(610, "good"), m(641, "good")]
    t = run(samples)
    assert t.looking_down_minutes(T0 + timedelta(seconds=641)) == 0


def test_looking_down_resets_on_absence():
    samples = [m(sec, "looking_down") for sec in range(0, 301, 30)]
    samples += [s(310, "no_person"), s(321, "no_person"), m(330, "looking_down")]
    t = run(samples)
    assert t.looking_down_minutes(T0 + timedelta(seconds=330)) == 0


def test_looking_down_resets_on_gap():
    t = run([m(0, "looking_down"), m(60, "looking_down"), m(200, "looking_down")])
    assert t.looking_down_minutes(T0 + timedelta(seconds=200)) == 0


def test_looking_down_resets_on_pause():
    t = run([m(0, "looking_down"), m(60, "looking_down"), s(70, "paused"), m(80, "looking_down")])
    assert t.looking_down_minutes(T0 + timedelta(seconds=80)) == 0


def post_samples(client, clock, kinds: list[tuple[int, str]]):
    for sec, cls in kinds:
        clock.now = T0 + timedelta(seconds=sec)
        body = m(sec, cls).model_dump(mode="json", exclude_none=True)
        assert client.post("/api/posture", json=body).status_code == 202


def test_context_shows_kind_and_looking_down(tmp_path):
    clock = FakeClock(T0)
    client = TestClient(create_app(db_path=tmp_path / "t.db", clock=clock))
    post_samples(client, clock, [(sec, "looking_down") for sec in range(0, 181, 20)])
    p = client.get("/api/context/current").json()["posture"]
    assert p["kind"] == "looking_down"
    assert p["looking_down_minutes"] == 3.0
    assert p["model"] == "face_shoulder"
    assert p["class_probs"]["looking_down"] == 1.0
    assert p["state"] == "good"


def test_looking_down_survives_restart(tmp_path):
    clock = FakeClock(T0)
    client = TestClient(create_app(db_path=tmp_path / "t.db", clock=clock))
    post_samples(client, clock, [(sec, "looking_down") for sec in range(0, 181, 20)])
    again = TestClient(create_app(db_path=tmp_path / "t.db", clock=clock))
    assert again.get("/api/context/current").json()["posture"]["looking_down_minutes"] == 3.0


def test_bad_kind_in_context(tmp_path):
    clock = FakeClock(T0)
    client = TestClient(create_app(db_path=tmp_path / "t.db", clock=clock))
    post_samples(client, clock, [(sec, "neck_forward") for sec in range(0, 16, 5)])  # 15초: 10초 WARNING ~ 20초 BAD 사이
    p = client.get("/api/context/current").json()["posture"]
    assert p["state"] == "warning" and p["bad_kind"] == "neck_forward"


def test_context_without_model_has_empty_kind(tmp_path):
    clock = FakeClock(T0)
    client = TestClient(create_app(db_path=tmp_path / "t.db", clock=clock))
    clock.now = T0
    client.post("/api/posture", json=s(0, "good").model_dump(mode="json", exclude_none=True))
    p = client.get("/api/context/current").json()["posture"]
    assert p["kind"] is None and p["bad_kind"] is None and p["looking_down_minutes"] == 0


assert GOOD_F and BAD_F  # 같은 샘플 정의를 쓴다
