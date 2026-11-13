import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 개발 중에는 /api 요청을 FastAPI 서버(8000)로, /posture-live 요청을 자세 분석 라이브 뷰(8001)로 넘긴다.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      // 자세 분석 프로세스의 라이브 뷰 서버 (posture/live.py). 영상·점 좌표는 FastAPI 서버를 거치지 않는다
      '/posture-live': {
        target: 'http://127.0.0.1:8001',
        rewrite: (path) => path.replace(/^\/posture-live/, ''),
      },
    },
  },
})
