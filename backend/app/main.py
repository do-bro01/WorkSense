from fastapi import FastAPI

from backend.app.api.routes import router

app = FastAPI(
    title="WorkSense API",
    version="0.1.0",
    description="ESP32 센서와 자세 분석 결과를 받아 현재 작업 상황과 권고를 제공한다.",
)
app.include_router(router)
