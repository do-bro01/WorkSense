# WorkSense 대시보드

React + Vite + TypeScript. 노트북 안에서 도는 로컬 웹이다.

```bash
npm install
npm run dev      # http://localhost:5173, /api 요청은 http://127.0.0.1:8000으로 전달
npm run build    # 타입 검사 + 빌드
npm run lint
```

- 서버 응답 형식은 [src/types.ts](src/types.ts)에 있고, 기준은 `backend/app/schemas.py`와 `docs/데이터형식.md`다.
- 서버와 함께 실행하려면 저장소 루트에서 `uv run python scripts/run.py`를 쓴다.
