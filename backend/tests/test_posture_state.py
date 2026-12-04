"""자세 상태 판정 (PROJECT_GUIDE.md 7장 상태 판정, docs/데이터형식.md 2번).

시간 조건은 샘플 개수가 아니라 captured_at 시간 차이로 센다.
"""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.posture import (
    ClassifyRule,
    PostureRule,
    PostureTracker,
    is_bad_sample,
)
from backend.app.schemas import PostureSampleIn

T0 = datetime(2026, 10, 28, 5, 0, tzinfo=timezone.utc)

RULE = PostureRule(
    warning_after_sec=30,
    bad_after_sec=180,
    recover_sec=10,
    max_gap_sec=90,
    absent_after_sec=10,
    classify=ClassifyRule(
        bad_prob_threshold=0.5,
        head_top_ratio_max=1.15,
        head_pitch_delta_deg_max=20,
    ),
)

GOOD_F = {"face_scale_ratio": 1.0, "head_top_ratio": 1.0, "head_pitch_delta_deg": 2.0}
BAD_F = {"face_scale_ratio": 1.05, "head_top_ratio": 1.30, "head_pitch_delta_deg": 14.0}


def s(sec: float, kind: str = "good", **kw) -> PostureSampleIn:
    base = {"captured_at": T0 + timedelta(seconds=sec), "camera_mode": "continuous"}
    if kind in ("good", "bad"):
        base |= {"status": "ok", "features": GOOD_F if kind == "good" else BAD_F}
    elif kind == "paused":
        base |= {"status": "paused", "pause_reason": "user"}
    else:
        base |= {"status": kind}
    return PostureSampleIn.model_validate(base | kw)


def run(samples) -> PostureTracker:
    tr = PostureTracker(RULE)
    for x in samples:
        tr.update(x)
    return tr


# ---------- 한 번의 분류 ----------


def test_label_has_priority_over_everything():
    assert is_bad_sample(s(0, "good", label="bad", bad_prob=0.1), RULE.classify) is True


def test_bad_prob_is_used_when_no_label():
    assert is_bad_sample(s(0, "good", bad_prob=0.8), RULE.classify) is True
    assert is_bad_sample(s(0, "bad", bad_prob=0.2), RULE.classify) is False


def test_rule_on_features_when_no_classifier_output():
    assert is_bad_sample(s(0, "good"), RULE.classify) is False
    assert is_bad_sample(s(0, "bad"), RULE.classify) is True
    # 지표 하나만 넘어도 나쁜 자세로 본다
    only_pitch = GOOD_F | {"head_pitch_delta_deg": 21.0}
    assert is_bad_sample(s(0, "good", features=only_pitch), RULE.classify) is True


# M1 실험 (docs/specs/자세분석_프로세스.md "M1 결과", 이동규 노트북) 자세별 평균
M1 = {
    "closer": {"face_scale_ratio": 1.078, "head_top_ratio": 0.762, "head_pitch_delta_deg": 15.6, "neck_ratio": 0.795},
    "neck_forward": {"face_scale_ratio": 1.020, "head_top_ratio": 1.272, "head_pitch_delta_deg": 10.8, "neck_ratio": 0.846},
    "head_down": {"face_scale_ratio": 1.053, "head_top_ratio": 1.303, "head_pitch_delta_deg": 22.4, "neck_ratio": 0.666},
    "slouch": {"face_scale_ratio": 1.257, "head_top_ratio": 1.523, "head_pitch_delta_deg": 28.5, "neck_ratio": 0.119},
}


def test_moving_closer_to_screen_is_not_bad_posture():
    # 몸 전체가 다가가면 이마가 오히려 올라간다. 예전 규칙(neck_ratio, pitch 12°)은 이것을 나쁜 자세로 잡았다
    assert is_bad_sample(s(0, "good", features=M1["closer"]), RULE.classify) is False


def test_m1_bad_postures_are_caught_by_head_top():
    for pose in ("neck_forward", "head_down", "slouch"):
        assert is_bad_sample(s(0, "good", features=M1[pose]), RULE.classify) is True, pose


def test_rule_works_without_shoulder_features():
    # 맥북처럼 어깨가 화면 아래로 잘려도 얼굴 값만으로 판단한다
    face_only = {"face_scale_ratio": 1.0, "head_top_ratio": 1.25, "head_pitch_delta_deg": 5.0}
    assert is_bad_sample(s(0, "good", features=face_only), RULE.classify) is True


def test_non_ok_sample_has_no_classification():
    assert is_bad_sample(s(0, "no_person"), RULE.classify) is None


# ---------- 상태 전환 ----------


def test_starts_unknown_then_good():
    tr = PostureTracker(RULE)
    assert tr.state == "unknown"
    tr.update(s(0))
    assert tr.state == "good"


def test_warning_after_30_seconds_of_bad():
    # 나쁜 자세가 1초에 시작했으므로 31초가 되면 30초 지속
    assert run([s(0)] + [s(t, "bad") for t in range(1, 32)]).state == "warning"
    assert run([s(0)] + [s(t, "bad") for t in range(1, 31)]).state == "good", "29초 지속은 아직 WARNING이 아니다"


def test_bad_after_three_minutes():
    tr = run([s(0)] + [s(t, "bad") for t in range(1, 182)])
    assert tr.state == "bad"


def test_sparse_samples_use_time_not_count():
    # 가끔 켜기(10초 간격): 샘플 4개만으로도 30초가 지나면 WARNING
    tr = run([s(0), s(10, "bad"), s(20, "bad"), s(30, "bad"), s(40, "bad")])
    assert tr.state == "warning"


def test_short_good_blip_does_not_reset_bad_streak():
    samples = [s(0)] + [s(t, "bad") for t in range(1, 20)]
    samples += [s(20), s(21)]  # 2초 동안 바른 자세 (물 마시기 등)
    samples += [s(t, "bad") for t in range(22, 35)]
    assert run(samples).state == "warning"


def test_good_for_recover_time_returns_to_good():
    samples = [s(0)] + [s(t, "bad") for t in range(1, 60)]
    samples += [s(t) for t in range(60, 71)]  # 10초 바른 자세
    assert run(samples).state == "good"


def test_single_bad_frame_never_reaches_warning():
    samples = [s(0), s(1, "bad")] + [s(t) for t in range(2, 60)]
    assert run(samples).state == "good"


# ---------- 자리 비움, 일시정지, 공백 ----------


def test_brief_no_person_frame_is_ignored():
    # 카메라가 한두 프레임 사람을 놓쳐도 상태와 나쁜 자세 시간이 유지된다.
    samples = [s(0)] + [s(t, "bad") for t in range(1, 20)] + [s(20, "no_person")]
    samples += [s(t, "bad") for t in range(21, 35)]
    tr = run(samples)
    assert tr.state == "warning"


def test_no_person_for_absent_time_resets_and_shows_unknown():
    samples = [s(0)] + [s(t, "bad") for t in range(1, 40)]
    samples += [s(t, "no_person") for t in range(40, 51)]  # 10초 이상 자리 비움
    tr = run(samples)
    assert tr.state == "unknown"
    tr.update(s(60, "bad"))
    assert tr.state == "good", "돌아온 뒤에는 처음부터 다시 센다"


def test_paused_shows_unknown():
    tr = run([s(0), s(5, "paused")])
    assert tr.state == "unknown"


def test_long_gap_restarts_counting():
    samples = [s(0)] + [s(t, "bad") for t in range(1, 25)] + [s(200, "bad"), s(210, "bad")]
    assert run(samples).state == "good"


def test_out_of_order_sample_is_ignored():
    tr = run([s(0), s(10)])
    tr.update(s(5, "bad"))
    assert tr.state == "good"
    assert tr.last_at == T0 + timedelta(seconds=10)


# ---------- 상태 시각 ----------


def test_state_since_marks_last_change():
    tr = run([s(0)] + [s(t, "bad") for t in range(1, 40)])
    assert tr.since == T0 + timedelta(seconds=31)


# ---------- BAD 1분, 경고 시간을 늘리면 BAD도 늘어남 (2026-11-24) ----------

from dataclasses import replace  # noqa: E402

RULE_1MIN = replace(RULE, bad_after_sec=60)


def run_rule(rule, samples) -> PostureTracker:
    tr = PostureTracker(rule)
    for x in samples:
        tr.update(x)
    return tr


def test_bad_after_one_minute():
    assert run_rule(RULE_1MIN, [s(0)] + [s(t, "bad") for t in range(1, 62)]).state == "bad"
    assert run_rule(RULE_1MIN, [s(0)] + [s(t, "bad") for t in range(1, 60)]).state == "warning"


def test_longer_warning_setting_pushes_bad_to_twice_warning():
    # 설정에서 경고를 1분으로 바꾸면 BAD는 2분 (1분 기준보다 경고가 늦어지지 않게)
    rule = replace(RULE_1MIN, warning_after_sec=60)
    assert run_rule(rule, [s(0)] + [s(t, "bad") for t in range(1, 62)]).state == "warning"
    assert run_rule(rule, [s(0)] + [s(t, "bad") for t in range(1, 122)]).state == "bad"
    assert PostureTracker(rule).bad_after_sec == 120
    assert PostureTracker(RULE_1MIN).bad_after_sec == 60


def test_bad_streak_seconds():
    tr = run_rule(RULE_1MIN, [s(0)] + [s(t, "bad") for t in range(1, 46)])
    assert tr.bad_streak_sec == 44  # 1초에 시작, 마지막 샘플 45초
    tr.update(s(46))
    tr.update(s(50))
    assert tr.bad_streak_sec == 45, "바른 자세가 시작되면(46초) 시간은 멈추고, 10초 전에는 끊지 않는다"
    tr.update(s(51, "bad"))
    assert tr.bad_streak_sec == 50, "짧은 바른 자세 뒤 다시 나쁜 자세면 처음부터가 아니라 이어서 센다"
    assert run_rule(RULE_1MIN, [s(0), s(1)]).bad_streak_sec == 0


def test_config_warning_10s_bad_20s():
    """2026-12-04 사용자 결정: 거북목 10초 WARNING, 20초 BAD."""
    from backend.app.config import load_posture_rule

    rule, _stale = load_posture_rule()
    assert (rule.warning_after_sec, rule.bad_after_sec) == (10, 20)
    tr = run_rule(rule, [s(0)] + [s(t, "bad") for t in range(1, 12)])
    assert tr.state == "warning", "나쁜 자세 10초에 WARNING"
    tr = run_rule(rule, [s(0)] + [s(t, "bad") for t in range(1, 22)])
    assert tr.state == "bad", "나쁜 자세 20초에 BAD"
    tr = run_rule(rule, [s(0)] + [s(t, "bad") for t in range(1, 10)])
    assert tr.state == "good", "9초는 아직 GOOD"
