"""WorkSense를 한 번에 실행한다. 맥과 윈도우에서 같이 쓴다.

    uv run python scripts/run.py           # 서버 + 대시보드 + 웹캠 자세 분석
    uv run python scripts/run.py --mock    # 웹캠 대신 가짜 ESP32·자세 데이터
    uv run python scripts/run.py --no-posture   # 웹캠 자세 분석 없이
    uv run python scripts/run.py --replay data/recordings/x.jsonl --speed 10   # 기록 배속 재생 (발표용)
    uv run python scripts/run.py --demo           # 발표 시연: 30분 시나리오를 10배속으로 (약 3분, 알림 포함)
    uv run python scripts/run.py --mock-sensors   # 웹캠 자세는 실제, 센서만 가짜 (ESP32 연결 전 시연)
    uv run python scripts/run.py --lan            # ESP32가 Wi-Fi로 값을 보낼 수 있게 서버를 같은 네트워크에 연다

Ctrl+C로 전부 종료한다. 자세 분석은 바른 자세 기준값이 등록될 때까지 카메라를 열지 않고 기다린다
(`uv run python -m posture.calibrate`).
"""

import argparse
import importlib.util
import os
import shutil
import signal
import socket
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


def lan_ip() -> str | None:
    """같은 네트워크의 다른 기기(ESP32)가 이 노트북에 접속할 때 쓸 IPv4 주소.

    UDP 소켓을 바깥 주소로 '연결'만 하면(패킷은 보내지 않는다) OS가 고른 내 주소를 알 수 있다.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def print_lan_hint() -> None:
    ip = lan_ip()
    print("[run] --lan: 서버를 같은 네트워크의 다른 기기에도 엽니다 (휴대폰 핫스팟처럼 믿을 수 있는 네트워크에서만 쓰세요).")
    if ip is None:
        print("[run] 이 노트북의 네트워크 주소를 찾지 못했습니다. Wi-Fi 연결을 확인하세요.")
    elif ip.startswith("192.0.0."):
        # 아이폰 핫스팟이 맥에 IPv6만 준 경우. ESP32는 이 주소로 닿지 않는다 (esp32/README.md)
        print(f"[run] 주소가 {ip}입니다. 핫스팟이 IPv6만 준 상태라 ESP32가 접속할 수 없습니다.")
        print("[run] 맥: 시스템 설정 → Wi-Fi → 핫스팟 세부사항 → TCP/IP → IPv6 구성을 '링크-로컬 전용'으로 바꾸고 다시 연결하세요.")
    else:
        print(f"[run] ESP32의 secrets.h에 넣을 서버 주소: http://{ip}:{API_PORT}")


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
    parser.add_argument("--replay", type=Path, help="기록 파일을 배속 재생 (별도 DB data/replay.db 사용)")
    parser.add_argument("--speed", type=float, default=10.0, help="--replay 배속 (기본 10)")
    parser.add_argument("--no-browser", action="store_true", help="브라우저를 열지 않음")
    parser.add_argument("--no-notify", action="store_true", help="데스크톱 알림을 끔")
    parser.add_argument("--no-posture", action="store_true", help="웹캠 자세 분석을 띄우지 않음")
    parser.add_argument("--demo", action="store_true", help="발표 시연 시나리오(backend/app/demo.py)를 배속 재생, 알림 포함")
    parser.add_argument("--mock-sensors", action="store_true", help="센서만 가짜 데이터, 자세는 웹캠")
    parser.add_argument("--lan", action="store_true", help="ESP32가 Wi-Fi로 접속할 수 있게 서버를 같은 네트워크에 연다")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if sum(map(bool, (args.mock, args.replay, args.demo, args.mock_sensors))) > 1:
        sys.exit("[run] --mock, --replay, --demo, --mock-sensors 중 하나만 쓸 수 있습니다.")
    if args.demo:
        sys.path.insert(0, str(ROOT))
        from backend.app.demo import write_demo

        args.replay = ROOT / "data" / "recordings" / "demo.jsonl"
        write_demo(args.replay)  # 매번 같은 시나리오를 새로 쓴다
    if args.replay:
        if not args.replay.exists():
            sys.exit(f"[run] 기록 파일이 없습니다: {args.replay}")
        # 실제 데이터와 섞이지 않도록 재생 전용 DB를 매번 새로 만든다
        replay_db = ROOT / "data" / "replay.db"
        for suffix in ("", "-wal", "-shm"):
            Path(f"{replay_db}{suffix}").unlink(missing_ok=True)
        os.environ["WORKSENSE_DB_PATH"] = str(replay_db)
        os.environ["WORKSENSE_CLOCK_SPEED"] = str(args.speed)
    # 데스크톱 알림: 기록 재생은 배속이라 알림이 몰려 오므로 끈다. 시연 시나리오는 알림이 2개뿐이라 켠다.
    # .env의 WORKSENSE_NOTIFY가 있으면 그 값을 따른다
    if (args.replay and not args.demo) or args.no_notify:
        os.environ["WORKSENSE_NOTIFY"] = "0"
    else:
        os.environ.setdefault("WORKSENSE_NOTIFY", "1")
    # 화면 잠금 감지: 기록 재생은 지난 기록이라 끈다
    os.environ["WORKSENSE_SCREEN_LOCK"] = "0" if args.replay else os.environ.get("WORKSENSE_SCREEN_LOCK", "1")

    node = shutil.which("node")
    if node is None:
        sys.exit("[run] node를 찾을 수 없습니다. Node 24를 설치했는지 확인하세요 (CLAUDE.md 참고).")
    vite = ROOT / "frontend" / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.exists():
        sys.exit("[run] frontend 의존성이 없습니다. 먼저 `cd frontend && npm install`을 실행하세요.")

    py = sys.executable
    server_cmd = [py, "-m", "uvicorn", "backend.app.main:create_app", "--factory", "--port", str(API_PORT)]
    if args.lan:
        server_cmd += ["--host", "0.0.0.0"]  # 기본(127.0.0.1)은 이 노트북 안에서만 접속된다
        print_lan_hint()
    if not args.replay:
        server_cmd.append("--reload")  # 재생 중에는 코드가 바뀌어도 배속 시계가 처음으로 돌아가지 않게 끈다
    procs = [
        start("서버", server_cmd),
        # npm run dev 대신 node로 Vite를 직접 실행한다. 윈도우에서 npm은 배치 파일(npm.cmd)이라
        # Ctrl+C 때 "일괄 작업을 끝내시겠습니까 (Y/N)?"가 뜨고 프로세스가 한 단계 더 생긴다.
        start("대시보드", [node, str(vite), "--port", str(WEB_PORT), "--strictPort"], ROOT / "frontend"),
    ]
    if args.mock or args.mock_sensors:
        time.sleep(2)  # 서버가 뜰 시간을 준다
        procs.append(start("가짜 ESP32", [py, "scripts/mock_esp32.py"]))
    if args.mock:
        procs.append(start("가짜 자세", [py, "scripts/mock_posture.py", "--live"]))
    elif not args.replay and not args.no_posture:
        if importlib.util.find_spec("mediapipe") is None:
            print("[run] 자세 분석 의존성이 없어 웹캠 분석은 건너뜁니다. `uv sync --group posture`로 설치하세요.")
        else:
            # 웹캠 자세 분석. 기준값이 없으면 카메라를 열지 않고 기다린다 (posture/README.md)
            procs.append(start("자세 분석", [py, "-m", "posture"]))
    if not args.no_browser:
        time.sleep(3)
        webbrowser.open(f"http://localhost:{WEB_PORT}")
    if args.replay:
        # 브라우저가 뜬 뒤에 시작해야 시연 첫 장면을 놓치지 않는다
        time.sleep(4 if args.demo and not args.no_browser else 2)
        procs.append(start("기록 재생", [py, "scripts/replay.py", str(args.replay), "--speed", str(args.speed)]))
    essential = procs[:2]  # 서버와 대시보드. 기록 재생은 끝나도 화면은 계속 띄워 둔다

    try:
        while all(p.poll() is None for p in essential):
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
