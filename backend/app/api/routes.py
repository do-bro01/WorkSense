from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, status

from backend.app.analysis.control import Control
from backend.app.database.db import Database
from backend.app.schemas import (
    CalibrationIn,
    CalibrationOut,
    ConnectionsView,
    ConnectionView,
    ContextOut,
    ControlIn,
    ControlOut,
    EnvironmentPoint,
    EnvironmentView,
    InterventionFeedbackIn,
    InterventionRecord,
    InterventionResponseIn,
    InterventionSummary,
    ModeView,
    NotifyMode,
    NotifyModeIn,
    NotifyModeOut,
    PauseReason,
    PostureSampleIn,
    PostureStatus,
    PostureView,
    SensorReadingIn,
    SessionRecord,
    SessionView,
    SettingsIn,
    SettingsOut,
)
from backend.app.services.context import ContextService
from backend.app.services.environment import EnvironmentMonitor
from backend.app.services.posture import PostureMonitor
from backend.app.services.session import SessionMonitor

router = APIRouter(prefix="/api")

MAX_HISTORY_MINUTES = 24 * 60


def _db(request: Request) -> Database:
    return request.app.state.db


def _env(request: Request) -> EnvironmentMonitor:
    return request.app.state.environment


def _posture(request: Request) -> PostureMonitor:
    return request.app.state.posture


def _session(request: Request) -> SessionMonitor:
    return request.app.state.session


def _context(request: Request) -> ContextService:
    return request.app.state.context


def _control(request: Request) -> Control:
    return request.app.state.control


def _control_out(request: Request) -> ControlOut:
    s = _control(request).state(_now(request))
    settings: SettingsOut = request.app.state.settings
    return ControlOut(
        paused=s.paused,
        pause_reason=s.reason,
        since=s.since,
        until=s.until,
        screen_locked=_context(request).screen_locked(),
        # 설정 화면에서 카메라 모드를 고른 경우에만 자세 분석에 알린다
        camera_mode=settings.camera_mode,
        camera_interval_sec=settings.camera_interval_sec if settings.camera_mode else None,
    )


def _now(request: Request) -> datetime:
    return request.app.state.clock()


@router.get("/health")
def health(request: Request) -> dict:
    db = _db(request)
    return {
        "status": "ok",
        "time": _now(request),
        "clock_speed": request.app.state.clock_speed,
        "stored": {
            "sensor": db.count("sensor_readings"),
            "posture": db.count("posture_readings"),
            "calibration": db.count("calibrations"),
        },
    }


@router.post("/sensors", status_code=status.HTTP_202_ACCEPTED)
def receive_sensors(reading: SensorReadingIn, request: Request) -> dict:
    received_at = _now(request)
    _db(request).insert_sensor(reading, received_at)
    _env(request).update(received_at, reading)
    # 대시보드를 열어 두지 않아도 데이터가 들어올 때마다 판단한다
    _context(request).evaluate(received_at)
    return {"received_at": received_at}


@router.post("/posture", status_code=status.HTTP_202_ACCEPTED)
def receive_posture(sample: PostureSampleIn, request: Request) -> dict:
    db = _db(request)
    db.insert_posture(sample, _now(request))
    state, bad = _posture(request).update(sample)
    _session(request).update(sample, state, bad)
    _context(request).evaluate(_now(request))
    # 자세 분석 프로세스는 이 번호가 자기가 쓰는 기준값 번호와 다르면 기준값을 다시 받는다.
    latest = db.latest_calibration()
    return {"received_at": _now(request), "latest_calibration_id": latest.id if latest else None}


@router.post("/calibration", status_code=status.HTTP_201_CREATED)
def save_calibration(calibration: CalibrationIn, request: Request) -> dict:
    saved_at = _now(request)
    new_id = _db(request).insert_calibration(calibration, saved_at)
    return {"id": new_id, "saved_at": saved_at}


@router.get("/calibration/latest")
def latest_calibration(request: Request) -> CalibrationOut:
    latest = _db(request).latest_calibration()
    if latest is None:
        raise HTTPException(status_code=404, detail="저장된 calibration이 없습니다")
    return latest


@router.get("/control")
def get_control(request: Request) -> ControlOut:
    """회의 모드·사용자 일시정지 상태. 자세 분석 프로세스가 몇 초마다 읽는다."""
    return _control_out(request)


@router.post("/control")
def set_control(body: ControlIn, request: Request) -> ControlOut:
    """대시보드 버튼으로 일시정지를 켜고 끈다."""
    now = _now(request)
    _control(request).set(now, body.paused, body.pause_reason.value if body.pause_reason else None)
    _context(request).evaluate(now)  # 다시 시작하면 바로 판단한다
    return _control_out(request)


@router.get("/environment/history")
def environment_history(
    request: Request, minutes: int = Query(60, ge=1, le=MAX_HISTORY_MINUTES)
) -> list[EnvironmentPoint]:
    since = _now(request) - timedelta(minutes=minutes)
    return [
        EnvironmentPoint(received_at=t, **r.model_dump(include={"co2_ppm", "temperature_c", "humidity_pct", "illuminance_lux"}))
        for t, r in _db(request).sensors_since(since)
    ]


@router.get("/posture/history")
def posture_history(
    request: Request, minutes: int = Query(60, ge=1, le=MAX_HISTORY_MINUTES)
) -> list[PostureSampleIn]:
    return _db(request).postures_since(_now(request) - timedelta(minutes=minutes))


@router.get("/sessions")
def recent_sessions(request: Request, limit: int = Query(20, ge=1, le=200)) -> list[SessionRecord]:
    """끝난 세션 목록, 최근 것부터."""
    _session(request).close_if_idle(_now(request))
    return _db(request).recent_sessions(limit)


@router.get("/interventions")
def recent_interventions(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[InterventionRecord]:
    """권고 기록과 결과(pending / followed / ignored), 최근 것부터."""
    _context(request).evaluate(_now(request))
    return _db(request).recent_interventions(limit)


@router.post("/interventions/{intervention_id}/feedback")
def intervention_feedback(intervention_id: int, body: InterventionFeedbackIn, request: Request) -> dict:
    """대시보드에서 '부적절한 알림'을 표시하거나 지운다 (평가: 잘못된 알림 비율)."""
    if not _db(request).set_intervention_feedback(intervention_id, body.inappropriate, _now(request)):
        raise HTTPException(status_code=404, detail="그런 권고 기록이 없습니다")
    return {"id": intervention_id, "inappropriate": body.inappropriate}


@router.post("/interventions/{intervention_id}/response")
def intervention_response(intervention_id: int, body: InterventionResponseIn, request: Request) -> InterventionRecord:
    """대시보드 반응 버튼: 했습니다(done) / 10분 뒤에(snooze). 자동 '따름' 판정은 그대로 한다."""
    record = _context(request).respond(intervention_id, body.response.value, _now(request))
    if record is None:
        raise HTTPException(status_code=404, detail="그런 권고 기록이 없습니다")
    return record


@router.get("/settings")
def get_settings(request: Request) -> SettingsOut:
    return request.app.state.settings


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request) -> SettingsOut:
    """설정 화면. 판정 기준은 바로 바뀌고, 카메라 설정은 자세 분석이 /api/control을 읽을 때 반영한다."""
    now = _now(request)
    _db(request).save_settings(body.model_dump(mode="json"), now)
    _posture(request).apply_settings(body.posture_warning_after_sec, body.looking_down_caution_min)
    request.app.state.settings = SettingsOut(**body.model_dump(), updated_at=now)
    _context(request).evaluate(now)
    return request.app.state.settings


@router.get("/settings/notify-mode")
def get_notify_mode(request: Request) -> NotifyModeOut:
    ctx = _context(request)
    return NotifyModeOut(mode=ctx.notify_mode, changed_at=ctx.notify_mode_changed_at)


@router.post("/settings/notify-mode")
def set_notify_mode(body: NotifyModeIn, request: Request) -> NotifyModeOut:
    """알림 방식을 바꾼다 (평가: 묶은 알림과 따로 알림을 하루씩 번갈아 쓴다)."""
    _context(request).set_notify_mode(body.mode.value, _now(request))
    return get_notify_mode(request)


@router.get("/interventions/summary")
def intervention_summary(
    request: Request, hours: int | None = Query(None, ge=1, le=24 * 365)
) -> InterventionSummary:
    """권고 수와 반응 집계. hours를 주면 최근 그 시간만 센다."""
    now = _now(request)
    _context(request).evaluate(now)
    return _db(request).intervention_summary(now - timedelta(hours=hours) if hours else None)


@router.get("/context/current")
def current_context(request: Request) -> ContextOut:
    db, env, pm, now = _db(request), _env(request), _posture(request), _now(request)
    result = _context(request).evaluate(now)  # 끝난 세션 정리도 여기서 한다
    snap, stats = _session(request).view(now)

    latest = db.latest_sensor()
    received_at, sensor = latest if latest else (None, None)
    # 센서가 끊겼거나 그 지표만 60초 넘게 값이 없으면, 마지막 값은 참고로 보여주되 상태는 비운다
    sensor_ok = _context(request).sensor_fresh(now)

    def env_state(metric: str) -> str | None:
        return env.state(metric) if _context(request).metric_fresh(metric, now) else None

    environment = EnvironmentView(
        updated_at=received_at,
        co2_ppm=sensor.co2_ppm if sensor else None,
        co2_state=env_state("co2_ppm"),
        temperature_c=sensor.temperature_c if sensor else None,
        temperature_state=env_state("temperature_c"),
        humidity_pct=sensor.humidity_pct if sensor else None,
        humidity_state=env_state("humidity_pct"),
        illuminance_lux=sensor.illuminance_lux if sensor else None,
        light_state=env_state("illuminance_lux"),
    )

    sample = db.latest_posture()
    posture = PostureView(
        updated_at=sample.captured_at if sample else None,
        state=pm.state(now),
        since=pm.since(now),
        bad_minutes=snap.bad_sample_minutes,
        features=sample.features if sample else None,
        kind=pm.kind(now),
        bad_kind=pm.bad_kind(now),
        looking_down_minutes=pm.looking_down_minutes(now),
        bad_streak_sec=pm.bad_streak_sec(now),
        warning_after_sec=pm.thresholds()[0],
        bad_after_sec=pm.thresholds()[1],
        class_probs=sample.class_probs if sample and not pm.is_stale(now) else None,
        model=sample.model if sample and not pm.is_stale(now) else None,
    )
    mode = ModeView(camera_mode=sample.camera_mode if sample else None)
    control = _control(request).state(now)
    if control.paused:
        mode = ModeView(
            paused=True,
            pause_reason=PauseReason(control.reason),
            camera_mode=mode.camera_mode,
            controlled=True,
            paused_until=control.until,
        )
    elif _context(request).screen_locked():
        mode = ModeView(paused=True, pause_reason=PauseReason.screen_locked, camera_mode=mode.camera_mode)
    elif sample and sample.status is PostureStatus.paused:
        mode = ModeView(paused=True, pause_reason=sample.pause_reason, camera_mode=sample.camera_mode)
    elif sample and sample.status is PostureStatus.camera_unavailable:
        mode = ModeView(paused=True, pause_reason=PauseReason.camera_unavailable, camera_mode=sample.camera_mode)

    camera_ok = sample is not None and not pm.is_stale(now) and sample.status is not PostureStatus.camera_unavailable
    connections = ConnectionsView(
        sensor=ConnectionView(connected=sensor_ok, last_seen=received_at),
        camera=ConnectionView(connected=camera_ok, last_seen=sample.captured_at if sample else None),
    )

    mode = mode.model_copy(update={"notify_mode": NotifyMode(_context(request).notify_mode)})
    speed = request.app.state.clock_speed
    if speed != 1:
        mode = mode.model_copy(update={"replay_speed": speed})
    return ContextOut(
        generated_at=now,
        environment=environment,
        posture=posture,
        issues=result.issues,
        recommendation=result.current,
        session=SessionView(
            active=snap.active,
            started_at=snap.started_at,
            work_minutes=snap.work_minutes,
            sitting_minutes=snap.sitting_minutes,
            on_break=snap.on_break,
            break_count=snap.break_count,
            warning_posture_minutes=snap.warning_posture_minutes,
            bad_posture_minutes=snap.bad_posture_minutes,
            **stats,
        ),
        mode=mode,
        connections=connections,
    )
