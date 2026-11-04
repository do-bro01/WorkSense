"""환경 상태 판정 규칙 (PROJECT_GUIDE.md 6장).

원시값 → EMA 평활화 → 히스테리시스 → 지속시간 조건 → 상태
"""

from datetime import datetime, timedelta, timezone

from backend.app.analysis.environment import (
    Band,
    MetricRule,
    MetricTracker,
    ema_step,
)

T0 = datetime(2026, 10, 28, 14, 0, tzinfo=timezone.utc)

# CO2: normal < 1000 ≤ caution < 1500 ≤ ventilate, 경계 아래로 50ppm 내려가야 해제
CO2 = MetricRule(
    bands=[Band("normal", None), Band("caution", 1000), Band("ventilate", 1500)],
    hysteresis=50,
    sustain_sec=60,
    ema_tau_sec=0,  # 평활화 없이 규칙만 확인
)


def feed(tracker: MetricTracker, values, start=T0, step_sec=10):
    t = start
    for v in values:
        tracker.update(t, v)
        t += timedelta(seconds=step_sec)
    return t


# ---------- EMA ----------


def test_ema_first_value_is_taken_as_is():
    assert ema_step(None, 800, dt_sec=5, tau_sec=60) == 800


def test_ema_moves_toward_new_value_by_time_constant():
    # dt가 tau와 같으면 차이의 약 63%만큼 움직인다.
    v = ema_step(1000, 2000, dt_sec=60, tau_sec=60)
    assert 1620 < v < 1650


def test_ema_with_zero_tau_follows_raw_value():
    assert ema_step(1000, 2000, dt_sec=5, tau_sec=0) == 2000


# ---------- 지속시간 ----------


def test_starts_unknown_and_takes_first_level_immediately():
    tr = MetricTracker(CO2)
    assert tr.state is None
    tr.update(T0, 700)
    assert tr.state == "normal"


def test_single_spike_does_not_change_state():
    tr = MetricTracker(CO2)
    feed(tr, [700, 700, 1800, 700, 700])
    assert tr.state == "normal"


def test_state_changes_only_after_sustain_time():
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    for sec in (10, 20, 30, 40, 50):
        tr.update(T0 + timedelta(seconds=sec), 1200)
        assert tr.state == "normal", f"{sec}초 만에 바뀌면 안 된다"
    tr.update(T0 + timedelta(seconds=70), 1200)  # 10초에 시작해 60초 지속
    assert tr.state == "caution"
    assert tr.since == T0 + timedelta(seconds=70)


def test_can_jump_two_levels_after_sustain():
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    feed(tr, [1700] * 8, start=T0 + timedelta(seconds=10))
    assert tr.state == "ventilate"


def test_sustain_uses_time_not_sample_count():
    # 샘플이 드문드문 와도 시간 차이가 지속시간을 넘으면 바뀐다.
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    tr.update(T0 + timedelta(seconds=10), 1200)
    tr.update(T0 + timedelta(seconds=75), 1200)
    assert tr.state == "caution"


# ---------- 히스테리시스 ----------


def test_hysteresis_keeps_state_just_below_threshold():
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    end = feed(tr, [1200] * 8, start=T0 + timedelta(seconds=10))
    assert tr.state == "caution"
    feed(tr, [980] * 10, start=end)  # 1000 - 50 = 950보다 높다
    assert tr.state == "caution"


def test_leaves_state_after_dropping_below_hysteresis_margin():
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    end = feed(tr, [1200] * 8, start=T0 + timedelta(seconds=10))
    feed(tr, [940] * 10, start=end)
    assert tr.state == "normal"


# ---------- 그 밖 ----------


def test_none_value_is_ignored():
    tr = MetricTracker(CO2)
    tr.update(T0, 700)
    tr.update(T0 + timedelta(seconds=10), None)
    assert tr.state == "normal"
    assert tr.value == 700


def test_last_value_at_skips_missing_values():
    tr = MetricTracker(CO2)
    assert tr.last_value_at is None
    tr.update(T0, 700)
    tr.update(T0 + timedelta(seconds=10), None)
    assert tr.last_value_at == T0


def test_after_a_long_gap_state_starts_over():
    # 밤새 센서가 꺼졌다가 켜지면, 어제의 '환기 권장'을 유지 시간 동안 끌고 오지 않는다
    tr = MetricTracker(CO2, reset_after_sec=60)
    for i in range(20):
        tr.update(T0 + timedelta(seconds=10 * i), 1700)
    assert tr.state == "ventilate"
    tr.update(T0 + timedelta(hours=10), 700)
    assert tr.state == "normal"
    assert tr.value == 700


def test_short_gap_keeps_state():
    tr = MetricTracker(CO2, reset_after_sec=60)
    for i in range(20):
        tr.update(T0 + timedelta(seconds=10 * i), 1700)
    tr.update(T0 + timedelta(seconds=10 * 19 + 30), 700)
    assert tr.state == "ventilate", "한 번 낮은 값은 유지 시간 전에는 상태를 바꾸지 않는다"


def test_two_sided_bands_for_temperature():
    temp = MetricRule(
        bands=[Band("low", None), Band("ok", 18), Band("high", 27)],
        hysteresis=0.5,
        sustain_sec=0,
        ema_tau_sec=0,
    )
    tr = MetricTracker(temp)
    tr.update(T0, 16)
    assert tr.state == "low"
    tr.update(T0 + timedelta(seconds=10), 22)
    assert tr.state == "ok"
    tr.update(T0 + timedelta(seconds=20), 28)
    assert tr.state == "high"
    tr.update(T0 + timedelta(seconds=30), 26.8)  # 27 - 0.5 = 26.5보다 높아서 유지
    assert tr.state == "high"
