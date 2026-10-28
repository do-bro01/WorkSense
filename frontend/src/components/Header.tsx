import type { ContextOut } from '../types'
import { PAUSE_LABELS } from '../format'

// 위쪽 막대: 통합 상태를 한눈에 보여준다.
export function Header({ context }: { context: ContextOut | null }) {
  let badge = { text: '연결 중', tone: 'muted' }
  if (context) {
    const { mode, recommendation, session } = context
    if (mode.paused) badge = { text: `일시정지 · ${PAUSE_LABELS[mode.pause_reason ?? ''] ?? ''}`, tone: 'muted' }
    else if (!session.active) badge = { text: '자리 비움', tone: 'muted' }
    else if (session.on_break) badge = { text: '휴식 중', tone: 'good' }
    else if (recommendation) badge = { text: '통합 권고', tone: 'bad' }
    else if (context.issues.length > 0) badge = { text: '통합 상태 · 주의', tone: 'warn' }
    else badge = { text: '통합 상태 · 정상', tone: 'good' }
  }

  return (
    <header className="top">
      <span className="brand">WorkSense</span>
      <span className="badges">
        {context?.mode.replay_speed && <span className="badge replay">기록 재생 ×{context.mode.replay_speed}</span>}
        <span className={`badge ${badge.tone}`}>{badge.text}</span>
      </span>
    </header>
  )
}
