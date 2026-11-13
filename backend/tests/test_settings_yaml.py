"""posture.yaml을 설정 화면 선택지에 없는 값(예: 45초)으로 바꿔도 서버가 시작된다 (최종 리뷰)."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import DEFAULT_POSTURE_CONFIG
from backend.app.main import create_app


def test_yaml_value_outside_choices_starts(tmp_path):
    cfg = tmp_path / "posture.yaml"
    cfg.write_text(Path(DEFAULT_POSTURE_CONFIG).read_text(encoding="utf-8").replace("warning_after_sec: 30", "warning_after_sec: 45"), encoding="utf-8")
    client = TestClient(create_app(db_path=tmp_path / "t.db", posture_config=cfg))
    body = client.get("/api/settings").json()
    assert body["posture_warning_after_sec"] == 45
    assert client.app.state.posture.tracker.rule.warning_after_sec == 45
