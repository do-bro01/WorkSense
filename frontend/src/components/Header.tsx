import type { ContextOut } from '../types'
import { PAUSE_LABELS } from '../format'
import { ControlButtons } from './ControlButtons'

// 위쪽 막대: 통합 상태를 한눈에 보여준다.
export function Header({ context, onControlChange }: { context: ContextOut | null; onControlChange: () => void }) {
  let badge = { text: '연결 중', tone: 'muted' }
  if (context) {
    const { mode, recommendation, session } = context
    if (mode.paused) badge = { text: `일시정지 · ${PAUSE_LABELS[mode.pause_reason ?? ''] ?? ''}`, tone: 'muted' }
    else if (!session.active) badge = { text: '자리 비움', tone: 'muted' }
    else if (session.on_break) badge = { text: '휴식 중', tone: 'good' }
    else if (recommendation) badge = { text: '통합 권고', tone: 'bad' }
    else if (!context.connections.sensor.connected || !context.connections.camera.connected)
      badge = { text: '통합 상태 · 일부 연결 끊김', tone: 'warn' }
    else if (context.issues.length > 0) badge = { text: '통합 상태 · 주의', tone: 'warn' }
    else badge = { text: '통합 상태 · 정상', tone: 'good' }
  }

  return (
    <header className="top">
      <span className="brand">WorkSense</span>
      <span className="badges">
        {context && (
          <span className="links" title="센서·카메라 연결 상태">
            <span className={context.connections.sensor.connected ? 'dot on' : 'dot off'} /> 센서
            <span className={context.connections.camera.connected ? 'dot on' : 'dot off'} /> 카메라
          </span>
        )}
        {context?.mode.replay_speed && <span className="badge replay">기록 재생 ×{context.mode.replay_speed}</span>}
        <span className={`badge ${badge.tone}`}>{badge.text}</span>
        {/* 기록 재생은 지난 기록을 보여주는 것이라 일시정지 버튼을 두지 않는다 */}
        {context && !context.mode.replay_speed && <ControlButtons mode={context.mode} onChange={onControlChange} />}
      </span>
    </header>
  )
}
