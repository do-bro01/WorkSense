import type { ContextOut } from '../types'
import { PAUSE_LABELS } from '../format'
import type { Theme } from '../useTheme'
import type { Route } from '../useHashRoute'
import { ControlButtons } from './ControlButtons'

function SunIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
    </svg>
  )
}

const NAV: [Route, string][] = [
  ['/', '대시보드'],
  ['/posture', '자세 보기'],
  ['/collect', '데이터 수집'],
  ['/settings', '설정'],
]

// 위쪽 막대: 통합 상태를 한눈에 보여준다.
export function Header({
  context,
  onControlChange,
  theme,
  onToggleTheme,
  route,
}: {
  context: ContextOut | null
  onControlChange: () => void
  theme: Theme
  onToggleTheme: () => void
  route: Route
}) {
  let badge = { text: '연결 중', tone: 'muted' }
  if (context) {
    const { mode, recommendation, session, connections } = context
    const anyLink = connections.sensor.connected || connections.camera.connected
    if (mode.paused && mode.pause_reason === 'break') badge = { text: '휴식 중', tone: 'good' }
    else if (mode.paused) badge = { text: `일시정지 · ${PAUSE_LABELS[mode.pause_reason ?? ''] ?? ''}`, tone: 'muted' }
    else if (mode.replay_speed && !anyLink) badge = { text: '재생 끝', tone: 'muted' }
    else if (!session.active) badge = { text: '자리 비움', tone: 'muted' }
    else if (session.on_break) badge = { text: '휴식 중', tone: 'good' }
    else if (recommendation) badge = { text: '통합 권고', tone: 'bad' }
    else if (!connections.sensor.connected || !connections.camera.connected)
      badge = { text: '통합 상태 · 일부 연결 끊김', tone: 'warn' }
    else if (context.issues.length > 0) badge = { text: '통합 상태 · 주의', tone: 'warn' }
    else badge = { text: '통합 상태 · 정상', tone: 'good' }
  }

  return (
    <header className="top">
      <span className="brand">
        {/* W의 마지막 획이 바르게 앉은 사람(머리·척추·허벅지)으로 이어진다 */}
        <svg className="brand-mark" viewBox="0 0 32 32" fill="none" aria-hidden="true">
          <path
            d="M4 11L8.5 24 13.5 15 18.5 24H27.5M18.5 24V14.5"
            stroke="currentColor"
            strokeWidth="3"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="18.5" cy="8" r="3.3" fill="var(--fresh-air)" />
        </svg>
        WorkSense
      </span>
      <nav className="nav" aria-label="화면">
        {NAV.map(([path, text]) => (
          <a key={path} href={`#${path}`} aria-current={route === path ? 'page' : undefined}>
            {text}
          </a>
        ))}
      </nav>
      <span className="badges">
        {context && (
          <span className="links" title="센서·카메라 연결 상태">
            <span>
              <span className={context.connections.sensor.connected ? 'dot on' : 'dot'} /> 센서
            </span>
            <span>
              <span className={context.connections.camera.connected ? 'dot on' : 'dot'} /> 카메라
            </span>
          </span>
        )}
        {context?.mode.replay_speed && <span className="badge replay">기록 재생 ×{context.mode.replay_speed}</span>}
        <span className={`badge ${badge.tone}`}>{badge.text}</span>
        {/* 기록 재생은 지난 기록을 보여주는 것이라 일시정지 버튼을 두지 않는다 */}
        {context && !context.mode.replay_speed && <ControlButtons mode={context.mode} onChange={onControlChange} />}
        <button
          className="icon-btn"
          onClick={onToggleTheme}
          aria-label={theme === 'dark' ? '라이트 모드로 바꾸기' : '다크 모드로 바꾸기'}
          title={theme === 'dark' ? '라이트 모드' : '다크 모드'}
        >
          {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
        </button>
      </span>
    </header>
  )
}
