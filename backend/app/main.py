"""FastAPI 앱 생성.

    uv run uvicorn backend.app.main:create_app --factory --port 8000

모듈을 import하는 것만으로 DB 파일이 생기지 않도록, 앱은 create_app()을 부를 때 만든다.
"""

import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI

from backend.app.analysis.control import Control

from backend.app.api.routes import router
from backend.app.clock import scaled_clock, utc_now
from backend.app.config import (
    DEFAULT_CONTEXT_CONFIG,
    DEFAULT_ENVIRONMENT_CONFIG,
    DEFAULT_POSTURE_CONFIG,
    DEFAULT_SESSION_CONFIG,
    db_path_from_env,
    load_context_config,
    load_control_auto_resume_min,
    load_environment_rules,
    load_posture_rule,
    load_sensor_stale_sec,
    load_session_rule,
)
from backend.app.database.db import Database
from backend.app.notify import Sender, sender_from_env
from pydantic import ValidationError

from backend.app.schemas import SettingsIn, SettingsOut
from backend.app.screen_lock import ScreenLockMonitor, monitor_from_env
from backend.app.services.context import ContextService
from backend.app.services.environment import EnvironmentMonitor
from backend.app.services.posture import PostureMonitor
from backend.app.services.session import SessionMonitor

# 서버를 다시 켰을 때 상태 복원에 쓰는 기록 길이
ENVIRONMENT_REPLAY = timedelta(minutes=30)
# 세션은 몇 시간 이어질 수 있어서 자세 기록은 더 길게 재생한다
POSTURE_REPLAY = timedelta(hours=12)


def create_app(
    db_path: Path | str | None = None,
    environment_config: Path = DEFAULT_ENVIRONMENT_CONFIG,
    posture_config: Path = DEFAULT_POSTURE_CONFIG,
    session_config: Path = DEFAULT_SESSION_CONFIG,
    context_config: Path = DEFAULT_CONTEXT_CONFIG,
    clock: Callable[[], datetime] | None = None,
    notify: Sender | None = None,
    screen_lock: ScreenLockMonitor | None = None,
) -> FastAPI:
    """notify, screen_lock을 주지 않으면 WORKSENSE_NOTIFY, WORKSENSE_SCREEN_LOCK 환경변수로 켠다 (기본 꺼짐)."""
    app = FastAPI(
        title="WorkSense API",
        version="0.2.0",
        description="ESP32 센서와 자세 분석 결과를 받아 현재 작업 상황과 권고를 제공한다.",
    )
    # 기록 재생 모드: WORKSENSE_CLOCK_SPEED=10이면 서버 시계가 10배 빠르게 간다 (scripts/replay.py와 함께 쓴다)
    clock_speed = float(os.environ.get("WORKSENSE_CLOCK_SPEED", "1"))
    if clock is None:
        clock = scaled_clock(clock_speed) if clock_speed != 1 else utc_now
    else:
        clock_speed = 1.0
    db = Database(db_path if db_path is not None else db_path_from_env())
    now = clock()
    sensor_stale_sec = load_sensor_stale_sec(environment_config)
    # 끊긴 지표의 상태를 쓰지 않는 기준(sensor_stale_sec)과 같은 시간이 지나면, 다시 들어온 값으로 처음부터 판정한다
    environment = EnvironmentMonitor(load_environment_rules(environment_config), reset_after_sec=sensor_stale_sec)
    environment.replay(db.sensors_since(now - ENVIRONMENT_REPLAY))
    posture = PostureMonitor(*load_posture_rule(posture_config))
    rule = posture.tracker.rule
    # 설정 화면 값 (없으면 yaml 값). 재생 전에 적용해야 복원한 상태가 같은 기준으로 계산된다
    saved = db.load_settings()
    settings = SettingsOut(
        posture_warning_after_sec=rule.warning_after_sec,
        looking_down_caution_min=rule.looking_down.caution_after_min,
    )
    if saved:
        try:
            chosen = SettingsIn(**saved[0])  # 예전에 저장한 값이 지금 선택지에 없으면 yaml 값을 쓴다
        except ValidationError:
            print("[settings] 저장된 설정이 지금 선택지와 맞지 않아 yaml 값을 씁니다.")
        else:
            settings = SettingsOut(**chosen.model_dump(), updated_at=saved[1])
            posture.apply_settings(settings.posture_warning_after_sec, settings.looking_down_caution_min)
    session = SessionMonitor(load_session_rule(session_config), db)
    for sample in db.postures_since(now - POSTURE_REPLAY):
        state, bad = posture.update(sample)
        session.update(sample, state, bad)
    session.close_if_idle(now)

    app.state.db = db
    app.state.environment = environment
    app.state.posture = posture
    app.state.settings = settings
    app.state.session = session
    app.state.sensor_stale_sec = sensor_stale_sec
    # 일시정지는 메모리에만 둔다. 서버를 다시 켜면 풀린다
    app.state.control = Control(load_control_auto_resume_min(context_config))
    app.state.context = ContextService(
        load_context_config(context_config),
        db,
        environment,
        posture,
        session,
        app.state.sensor_stale_sec,
        control=app.state.control,
        notify=notify if notify is not None else sender_from_env(),
        screen_lock=screen_lock if screen_lock is not None else monitor_from_env(),
    )
    app.state.clock = clock
    app.state.clock_speed = clock_speed
    app.include_router(router)
    return app
