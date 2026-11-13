"""서버 API 호출 (데이터형식.md 2·3번). 실패하면 httpx.HTTPError를 그대로 올려 부르는 쪽이 정한다."""

import os
from datetime import datetime

import httpx

from posture.features import AbsoluteFeatures

DEFAULT_URL = os.environ.get("WORKSENSE_API_URL", "http://127.0.0.1:8000")


class ServerApi:
    def __init__(self, http: httpx.Client):
        # 테스트에서는 FastAPI TestClient(httpx.Client를 상속)를 그대로 넘긴다
        self.http = http

    def is_up(self) -> bool:
        try:
            return self.http.get("/api/health").status_code == 200
        except httpx.HTTPError:
            return False

    def control(self) -> dict | None:
        """대시보드 일시정지·화면 잠금 상태 (GET /api/control). 읽지 못하면 None이고, 그동안은 평소처럼 분석한다."""
        try:
            res = self.http.get("/api/control")
        except httpx.HTTPError:
            return None
        return res.json() if res.status_code == 200 else None

    def set_control(self, paused: bool, reason: str | None = None) -> None:
        """POST /api/control. 휴식 중 돌아온 것을 확인하면 휴식을 끝낼 때 쓴다."""
        body = {"paused": paused} | ({"pause_reason": reason} if paused else {})
        self.http.post("/api/control", json=body).raise_for_status()

    def latest_calibration(self) -> tuple[int, AbsoluteFeatures] | None:
        """가장 최근 기준값과 번호. 등록한 적이 없으면 None."""
        res = self.http.get("/api/calibration/latest")
        if res.status_code == 404:
            return None
        res.raise_for_status()
        body = res.json()
        return body["id"], AbsoluteFeatures(**body["baseline"])

    def save_calibration(self, baseline: AbsoluteFeatures, captured_at: datetime, duration_sec: float, sample_count: int) -> int:
        res = self.http.post(
            "/api/calibration",
            json={
                "captured_at": captured_at.isoformat(),
                "duration_sec": duration_sec,
                "sample_count": sample_count,
                "baseline": baseline.as_baseline(),
            },
        )
        res.raise_for_status()
        return res.json()["id"]

    def send(self, sample: dict) -> int | None:
        """샘플 하나를 보내고, 서버의 최신 기준값 번호를 돌려준다. 내가 쓰는 번호와 다르면 기준값을 다시 받는다."""
        res = self.http.post("/api/posture", json=sample)
        res.raise_for_status()
        return res.json()["latest_calibration_id"]
