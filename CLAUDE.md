# CLAUDE.md

이 저장소에서 작업하는 Claude Code가 매번 따르는 규칙이다. 기능, 범위, 확정된 결정은 [PROJECT_GUIDE.md](PROJECT_GUIDE.md)를 따른다. 구현을 시작하기 전에 PROJECT_GUIDE.md를 먼저 읽는다.

## 개발 환경 버전 (고정)

| 도구 | 버전 | 고정 파일 |
| --- | --- | --- |
| Python | 3.12 | `.python-version` |
| Node.js | 24 (LTS) | `.nvmrc` |
| Python 패키지 관리 | uv | `pyproject.toml`, `uv.lock` (코드 폴더를 만들 때 생성) |

팀원 노트북은 macOS(김도형)와 Windows(이동규)다. 두 OS에서 같은 버전을 쓴다.

### 작업 전 확인

세션에서 Python이나 Node 명령을 처음 실행하기 전에 버전을 확인한다.

```bash
uv run python --version   # 3.12.x 여야 한다
node -v                   # v24.x 여야 한다
```

버전이 다르면 작업을 진행하지 말고, 아래 설치 방법을 사용자에게 안내한다. **고정 버전을 현재 설치된 버전에 맞춰 바꾸지 않는다.**

### 규칙

- 시스템 Python이나 전역 `pip`를 직접 쓰지 않는다. 가상환경 생성, 패키지 추가, 실행은 `uv`로 한다 (`uv venv`, `uv add`, `uv run`, `uv sync`).
- `pyproject.toml`을 만들 때 `requires-python = ">=3.12,<3.13"`을 넣는다.
- `package.json`을 만들 때 `"engines": { "node": ">=24 <25" }`를 넣는다.
- 의존성을 추가하면 lock 파일(`uv.lock`, `package-lock.json`)도 함께 커밋한다.
- `.python-version`, `.nvmrc`, 위 버전 범위를 바꿔야 할 이유가 생기면 바꾸기 전에 사용자에게 묻는다.

### 설치 방법

**macOS**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # uv가 없을 때
uv python install 3.12
nvm install 24 && nvm use 24                       # 저장소 폴더에서 `nvm use`만 해도 .nvmrc를 읽는다
```

**Windows (PowerShell)**

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # uv가 없을 때
uv python install 3.12
nvm install 24     # nvm-windows 사용 시. nvm-windows는 .nvmrc를 자동으로 읽지 않는다
nvm use 24
```

nvm 대신 fnm을 쓰면 저장소 폴더에서 `fnm use`만으로 `.nvmrc`의 버전을 맞출 수 있다.

## 작업 규칙 요약

- 코드는 macOS와 Windows 둘 다에서 동작해야 한다. 경로는 `pathlib`로 다루고, OS 전용 기능은 한 모듈에 감싼다.
- 서비스 키, Wi-Fi 비밀번호는 `.env`에만 넣고 커밋하지 않는다. 필요한 키 이름은 `.env.example`에 적는다.
- `main`에 직접 커밋하지 않고 기능 브랜치에서 작업한 뒤 PR로 합친다.
- 그 밖의 원칙은 PROJECT_GUIDE.md 15장을 따른다.
