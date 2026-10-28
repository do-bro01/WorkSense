from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

from backend.app.schemas import (
    CalibrationIn,
    CalibrationOut,
    ContextOut,
    EnvironmentView,
    ModeView,
    PauseReason,
    PostureSampleIn,
    PostureStatus,
    PostureView,
    SensorReadingIn,
    SessionView,
)
from backend.app.store import store

router = APIRouter(prefix="/api")


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "time": _now(), "received": store.counts}


@router.post("/sensors", status_code=status.HTTP_202_ACCEPTED)
def receive_sensors(reading: SensorReadingIn) -> dict:
    store.sensor = reading
    store.sensor_received_at = _now()
    store.counts["sensor"] += 1
    return {"received_at": store.sensor_received_at}


@router.post("/posture", status_code=status.HTTP_202_ACCEPTED)
def receive_posture(sample: PostureSampleIn) -> dict:
    store.posture = sample
    store.counts["posture"] += 1
    # 자세 분석 프로세스는 이 번호가 자기가 쓰는 기준값 번호와 다르면 기준값을 다시 받는다.
    latest_id = store.calibration.id if store.calibration else None
    return {"received_at": _now(), "latest_calibration_id": latest_id}


@router.post("/calibration", status_code=status.HTTP_201_CREATED)
def save_calibration(calibration: CalibrationIn) -> dict:
    next_id = store.calibration.id + 1 if store.calibration else 1
    store.calibration = CalibrationOut(id=next_id, **calibration.model_dump())
    return {"id": next_id, "saved_at": _now()}


@router.get("/calibration/latest")
def latest_calibration() -> CalibrationOut:
    if store.calibration is None:
        raise HTTPException(status_code=404, detail="저장된 calibration이 없습니다")
    return store.calibration


@router.get("/context/current")
def current_context() -> ContextOut:
    # 뼈대 단계: 최근 수신값을 그대로 보여준다.
    # 환경·자세 상태 판정, 세션, 권고는 analysis 모듈을 만들면서 채운다.
    sensor = store.sensor
    environment = EnvironmentView(
        updated_at=store.sensor_received_at,
        co2_ppm=sensor.co2_ppm if sensor else None,
        temperature_c=sensor.temperature_c if sensor else None,
        humidity_pct=sensor.humidity_pct if sensor else None,
        illuminance_lux=sensor.illuminance_lux if sensor else None,
    )
    sample = store.posture
    posture = PostureView(
        updated_at=sample.captured_at if sample else None,
        features=sample.features if sample else None,
    )
    mode = ModeView(camera_mode=sample.camera_mode if sample else None)
    if sample and sample.status is PostureStatus.paused:
        mode = ModeView(paused=True, pause_reason=sample.pause_reason, camera_mode=sample.camera_mode)
    elif sample and sample.status is PostureStatus.camera_unavailable:
        mode = ModeView(paused=True, pause_reason=PauseReason.camera_unavailable, camera_mode=sample.camera_mode)
    return ContextOut(
        generated_at=_now(),
        environment=environment,
        posture=posture,
        session=SessionView(),
        mode=mode,
    )
