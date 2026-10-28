"""WorkSense를 한 번에 실행한다. 맥과 윈도우에서 같이 쓴다.

    uv run python scripts/run.py           # 서버 + 대시보드
    uv run python scripts/run.py --mock    # 가짜 ESP32·자세 데이터까지

Ctrl+C로 전부 종료한다. 자세 분석 프로세스는 만든 뒤 여기에 추가한다.
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_PORT = 8000
WEB_PORT = 5173


def load_dotenv(path: Path) -> None:
    """`.env`의 KEY=VALUE 줄을 환경 변수로 읽는다. 이미 설정된 값은 덮어쓰지 않는다.

    하위 프로세스(서버, mock 스크립트)는 이 환경 변수를 그대로 물려받는다.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


def start(name: str, cmd: list[str], cwd: Path = ROOT) -> subprocess.Popen:
    print(f"[run] {name} 시작: {' '.join(cmd)}")
    return subprocess.Popen(cmd, cwd=cwd)


def _ignore_stop_signals() -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


def _stop(*_) -> None:
    # 종료 신호는 터미널과 `uv run`을 거쳐 두 번 들어올 수 있다.
    # 두 번째 신호가 정리 도중에 끼어들지 않도록, 첫 신호를 받는 즉시 이후 신호를 끈다.
    _ignore_stop_signals()
    raise KeyboardInterrupt


def main() -> None:
    # 부모가 SIGINT를 무시하도록 실행한 경우에도 Ctrl+C를 받고,
    # IDE 중지 버튼 같은 SIGTERM에도 하위 프로세스를 함께 정리한다.
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    parser = argparse.ArgumentParser(description="WorkSense 실행")
    parser.add_argument("--mock", action="store_true", help="가짜 센서·자세 데이터도 함께 실행")
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않음")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")

    node = shutil.which("node")
    if node is None:
        sys.exit("[run] node를 찾을 수 없습니다. Node 24를 설치했는지 확인하세요 (CLAUDE.md 참고).")
    vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists():
        sys.exit("[run] frontend 의존성이 없습니다. 먼저 `cd frontend && npm install`을 실행하세요.")

    py = sys.executable
    procs = [
        start("서버", [py, "-m", "uvicorn", "backend.app.main:create_app", "--factory", "--port", str(API_PORT), "--reload"]),
        # npm run dev 대신 node로 Vite를 직접 실행한다. 윈도우에서 npm은 배치 파일(npm.cmd)이라
        # Ctrl+C 때 "일괄 작업을 끝내시겠습니까 (Y/N)?"가 뜨고 프로세스가 한 단계 더 생긴다.
        start("대시보드", [node, str(vite), "--port", str(WEB_PORT), "--strictPort"], ROOT / "frontend"),
    ]
    if args.mock:
        time.sleep(2)  # 서버가 뜰 시간을 준다
        procs.append(start("가짜 ESP32", [py, "scripts/mock_esp32.py"]))
        procs.append(start("가짜 자세", [py, "scripts/mock_posture.py"]))

    if not args.no_browser:
        time.sleep(3)
        webbrowser.open(f"http://localhost:{WEB_PORT}")

    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("[run] 프로세스 하나가 종료되어 전체를 멈춥니다.")
    except KeyboardInterrupt:
        print("\n[run] 종료합니다.")
    finally:
        _ignore_stop_signals()
        for p in procs:
            if p.poll() is None:
                if os.name == "nt":
                    # 윈도우는 부모만 끝내면 하위 프로세스(uvicorn 리로드 워커 등)가 남을 수 있어 프로세스 트리째 종료한다.
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
                else:
                    p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
