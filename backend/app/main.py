"""FastAPI 앱 생성.

    uv run uvicorn backend.app.main:create_app --factory --port 8000

모듈을 import하는 것만으로 DB 파일이 생기지 않도록, 앱은 create_app()을 부를 때 만든다.
"""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI

from backend.app.api.routes import router
from backend.app.config import DEFAULT_ENVIRONMENT_CONFIG, db_path_from_env, load_environment_rules
from backend.app.database.db import Database
from backend.app.services.environment import EnvironmentMonitor

# 서버를 다시 켰을 때 상태 복원에 쓰는 기록 길이
REPLAY_WINDOW = timedelta(minutes=30)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_app(
    db_path: Path | str | None = None,
    environment_config: Path = DEFAULT_ENVIRONMENT_CONFIG,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    app = FastAPI(
        title="WorkSense API",
        version="0.2.0",
        description="ESP32 센서와 자세 분석 결과를 받아 현재 작업 상황과 권고를 제공한다.",
    )
    db = Database(db_path if db_path is not None else db_path_from_env())
    monitor = EnvironmentMonitor(load_environment_rules(environment_config))
    monitor.replay(db.sensors_since(clock() - REPLAY_WINDOW))

    app.state.db = db
    app.state.environment = monitor
    app.state.clock = clock
    app.include_router(router)
    return app
