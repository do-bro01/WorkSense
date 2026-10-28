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

## 스킬과 플러그인

`.claude/settings.json`에 프로젝트 플러그인으로 **Superpowers**(claude-plugins-official)가 켜져 있다. `.claude/skills/`에는 Anthropic 공식 저장소(anthropics/skills, Apache 2.0)에서 가져온 **webapp-testing**과 **frontend-design**이 있다.

| 작업 | 규칙 |
| --- | --- |
| 새 기능 (서버 API, 자세 분석, Context Engine 등) | brainstorming → writing-plans로 계획을 세우고 사용자 승인 후 시작한다 |
| 오타, 문서 수정, 작은 수정 | 계획 단계 없이 바로 수정한다 |
| Context Engine, 환경 판정 같은 순수 로직 | test-driven-development로 테스트를 먼저 쓴다 |
| ESP32 펌웨어, 카메라 연결 | TDD를 고집하지 않는다. 실제 장치에서 동작을 확인한다 |
| 원인을 모르는 버그 (특히 하드웨어) | systematic-debugging으로 계층을 나눠 원인을 찾는다 |
| 완료 보고 전 | verification-before-completion으로 실제 동작을 확인한다 |
| 대시보드 화면 | frontend-design은 참고만 한다. 화려함보다 상태를 한눈에 읽을 수 있는 것이 우선이다. 완성 후 webapp-testing으로 확인한다 |

- 서브에이전트를 여러 개 띄우는 방식(subagent-driven-development, dispatching-parallel-agents)은 토큰을 많이 쓰므로, 큰 기능에만 쓰고 쓰기 전에 사용자에게 묻는다.
- webapp-testing은 Playwright가 필요하다. 쓰게 되면 `uv add --dev playwright`로 추가한다.
- 출처를 확인하지 않은 스킬이나 플러그인은 추가하지 않는다. 추가하기 전에 내용을 읽고 사용자에게 묻는다.

## 작업 규칙 요약

- 코드는 macOS와 Windows 둘 다에서 동작해야 한다. 경로는 `pathlib`로 다루고, OS 전용 기능은 한 모듈에 감싼다.
- 서비스 키, Wi-Fi 비밀번호는 `.env`에만 넣고 커밋하지 않는다. 필요한 키 이름은 `.env.example`에 적는다.
- `main`에 직접 커밋하지 않고 기능 브랜치에서 작업한 뒤 PR로 합친다.
- 그 밖의 원칙은 PROJECT_GUIDE.md 15장을 따른다.
