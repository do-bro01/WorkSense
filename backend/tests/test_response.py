"""권고 반응 버튼과 "왜?" 설명 (설계 2026-11-13 6.7, 6.8).

- 했습니다(done): 화면에서 내린다. 자동 '따름' 판정은 그대로 하고, 무시 배율에서는 따른 것으로 센다
- 10분 뒤에(snooze): 화면에서 내리고, 10분 뒤 조건이 아직 맞으면 쿨다운과 상관없이 다시 낸다
- 묶은 권고에는 따로 알렸다면 냈을 문구 목록(separate_messages)을 붙인다
"""

import sqlite3
from datetime import timedelta

from backend.app.analysis.context import Recommender
from backend.app.analysis.intervention import IgnorePenalty
from backend.app.database.db import Database
from backend.tests.test_context_rules import CFG, situation
from backend.tests.test_db_migration import make_old_db
from backend.tests.test_evaluation import make_alert

FIX_POSTURE = "고개가 화면 쪽으로 숙여져 있습니다. 자세를 바로 해 주세요."
VENTILATE = "공기가 탁해졌습니다. 창문을 열어 환기해 주세요."


def ventilate(minutes, **kw):
    return situation(minutes, co2_state="ventilate", co2_ppm=1500, **kw)


# ---------- 왜? ----------


def test_separate_messages_listed_for_combined():
    rec = Recommender(CFG).step(ventilate(0, posture_state="warning")).current
    assert rec.rule_id == "break_and_ventilate"
    assert rec.separate_messages == [FIX_POSTURE, VENTILATE]


def test_single_issue_has_no_separate_messages():
    rec = Recommender(CFG).step(ventilate(0)).current
    assert rec.rule_id == "ventilate" and rec.separate_messages == []


# ---------- 했습니다 ----------


def test_done_hides_current_until_cooldown():
    r = Recommender(CFG)
    sit = situation(0, posture_state="warning")
    assert r.step(sit).current
    r.done(sit.now)
    assert r.step(situation(1, posture_state="warning")).current is None
    assert r.step(situation(16, posture_state="warning")).new  # fix_posture 쿨다운 15분 뒤 다시


# ---------- 10분 뒤에 ----------


def test_snooze_hides_then_reissues_after_10min_ignoring_cooldowns():
    r = Recommender(CFG)
    sit = ventilate(0)
    r.step(sit)
    r.snooze("ventilate", sit.now + timedelta(minutes=10))
    res = r.step(ventilate(5))
    assert res.current is None and not res.new
    [(rec, rule_id)] = r.step(ventilate(10)).new  # 쿨다운 30분·전체 간격과 상관없이
    assert rule_id == "ventilate"
    assert not r.step(ventilate(11)).new  # 다시 낸 뒤에는 미루기 기록이 없다


def test_snooze_higher_rule_wins():
    r = Recommender(CFG)
    r.step(ventilate(0))
    r.snooze("ventilate", ventilate(0).now + timedelta(minutes=10))
    [(rec, rule_id)] = r.step(ventilate(10, posture_state="warning")).new
    assert rule_id == "break_and_ventilate"


def test_snooze_cleared_when_condition_gone():
    r = Recommender(CFG)
    r.step(ventilate(0))
    r.snooze("ventilate", ventilate(0).now + timedelta(minutes=10))
    r.step(situation(5))  # CO2가 정상으로
    assert not r.step(ventilate(12)).new  # 미루기가 지워져 원래 쿨다운(30분)을 따른다


def test_snoozed_and_done_in_penalty():
    p = IgnorePenalty(CFG.interventions)
    for _ in range(3):
        p.record("ventilate", "ignored", "snooze")
    assert p.multiplier("ventilate") == 1.0
    for _ in range(3):
        p.record("ventilate", "ignored")
    assert p.multiplier("ventilate") > 1.0
    p.record("ventilate", "ignored", "done")  # 했습니다라고 한 사람에게는 간격을 늘리지 않는다
    assert p.multiplier("ventilate") == 1.0


# ---------- API ----------


def test_recommendation_has_intervention_id(client, clock):
    alert = make_alert(client, clock)
    rec = client.get("/api/context/current").json()["recommendation"]
    assert rec["intervention_id"] == alert["id"]
    assert rec["rule_id"] == alert["rule_id"]


def test_response_done_hides_recommendation(client, clock):
    alert = make_alert(client, clock)
    res = client.post(f"/api/interventions/{alert['id']}/response", json={"response": "done"})
    assert res.status_code == 200
    assert res.json()["user_response"] == "done" and res.json()["user_response_at"]
    assert client.get("/api/context/current").json()["recommendation"] is None
    assert client.get("/api/interventions").json()[0]["user_response"] == "done"


def test_response_snooze_hides_recommendation(client, clock):
    alert = make_alert(client, clock)
    client.post(f"/api/interventions/{alert['id']}/response", json={"response": "snooze"})
    assert client.get("/api/context/current").json()["recommendation"] is None


def test_response_404(client):
    assert client.post("/api/interventions/999/response", json={"response": "done"}).status_code == 404


def test_response_invalid(client, clock):
    alert = make_alert(client, clock)
    assert client.post(f"/api/interventions/{alert['id']}/response", json={"response": "later"}).status_code == 422


def test_migration_adds_user_response(tmp_path):
    path = tmp_path / "old.db"
    make_old_db(path)
    Database(path).close()
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(interventions)")}
    assert {"user_response", "user_response_at"} <= cols
