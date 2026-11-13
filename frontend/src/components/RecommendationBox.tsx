import { useMemo } from 'react'
import type { ContextOut, Issue } from '../types'
import { ISSUE_LABELS, SEVERITY_LABELS, toneOf, type Tone } from '../format'
import { EngineNetwork, type EnginePhase, type EngineSignal } from './EngineNetwork'

function issueText(i: Issue): string {
  return `${ISSUE_LABELS[i.type]} ${SEVERITY_LABELS[i.severity]}${i.trend === 'worsening' ? '(악화 중)' : ''}`
}

/** 실제 상태 → 판단 엔진 네트워크의 단계. 장식으로 돌지 않게 상태와 묶는다. */
function enginePhase(c: ContextOut): EnginePhase {
  const sensor = c.connections.sensor.connected
  const camera = c.connections.camera.connected
  // 일시정지, 끊김, 자리 비움·휴식: 잴 대상이 없으니 대기
  if (c.mode.paused || (!sensor && !camera) || !c.session.active || c.session.on_break) return 'dim'
  const e = c.environment
  const warming = sensor && [e.co2_state, e.temperature_state, e.humidity_state, e.light_state].some((s) => s == null)
  // 자세를 아직 판정하지 못했거나(확인 중, 기준값 등록 전) 센서가 예열 중이면 분석 중
  if (c.posture.state === 'unknown' || warming) return 'analyzing'
  return 'stable'
}

function sittingTone(c: ContextOut): Tone {
  const i = c.issues.find((x) => x.type === 'sitting')
  if (i) return i.severity === 'caution' ? 'warn' : 'bad'
  return c.session.active ? 'good' : 'muted'
}

function engineSignals(c: ContextOut): EngineSignal[] {
  const active = new Set(c.issues.map((i) => i.type))
  const e = c.environment
  return [
    { key: 'co2', label: 'CO2', tone: toneOf(e.co2_state), active: active.has('co2') },
    { key: 'temperature', label: '온도', tone: toneOf(e.temperature_state), active: active.has('temperature') },
    { key: 'humidity', label: '습도', tone: toneOf(e.humidity_state), active: active.has('humidity') },
    { key: 'light', label: '조도', tone: toneOf(e.light_state), active: active.has('light') },
    // 오래 아래 보기도 자세 노드에서 빛이 모인다 (노드 6개 유지)
    { key: 'posture', label: '자세', tone: toneOf(c.posture.state), active: active.has('posture') || active.has('looking_down') },
    { key: 'sitting', label: '착석', tone: sittingTone(c), active: active.has('sitting') },
  ]
}

// 가장 먼저 보이는 칸. 지금 할 행동 하나, 없으면 지금 상태를 한 문장으로.
// 오른쪽 네트워크는 판단 엔진의 실제 상태다 (EngineNetwork 설명 참고).
export function RecommendationBox({ context }: { context: ContextOut }) {
  const rec = context.recommendation
  const phase = enginePhase(context)
  const signals = useMemo(() => engineSignals(context), [context])
  const replayEnded =
    context.mode.replay_speed != null && !context.mode.paused && !context.connections.sensor.connected && !context.connections.camera.connected

  let tone = 'calm'
  let label = '지금 상태'
  let main = '지금은 괜찮아요'
  let sub: string | null = '환경과 자세 모두 기준 안에 있어요.'
  if (rec) {
    tone = 'alert'
    label = '지금 할 일'
    main = rec.message
    sub = null
  } else if (context.mode.paused && context.mode.pause_reason === 'break') {
    tone = 'calm'
    label = '휴식 중'
    main = '편하게 쉬세요'
    sub = '자리를 떠났다가 돌아오면 자동으로 다시 시작해요. 자리에서 쉬었다면 "휴식 끝"을 눌러 주세요.'
  } else if (context.mode.paused) {
    tone = 'notice'
    label = '일시정지'
    main = '일시정지 중이라 권고와 알림을 보류합니다.'
    sub = context.issues.length ? `지켜보는 중: ${context.issues.map(issueText).join(' · ')}` : null
  } else if (replayEnded) {
    tone = 'idle'
    label = '시연'
    main = '시연 기록 재생이 끝났어요'
    sub = '아래 권고 기록과 세션 요약에서 결과를 볼 수 있어요.'
  } else if (context.session.on_break) {
    tone = 'calm'
    label = '휴식 중'
    main = '잘 쉬고 있어요'
    sub = '돌아오면 자세와 환경을 다시 판단해요.'
  } else if (!context.session.active) {
    tone = 'idle'
    label = '대기'
    main = '자리에 앉으면 측정을 시작해요'
    sub = null
  } else if (context.issues.length) {
    tone = 'notice'
    label = '지켜보는 중'
    main = '아직 행동할 만큼은 아니에요'
    sub = context.issues.map(issueText).join(' · ')
  }

  return (
    // 새 권고가 나올 때마다 key가 바뀌어 등장 애니메이션이 다시 돈다
    <section key={rec?.issued_at ?? tone} className={`now ${tone} rise`} aria-live="polite">
      <div className="now-text">
        <p className="now-label">{label}</p>
        <p className="now-main">{main}</p>
        {sub && <p className="now-sub">{sub}</p>}
        {rec && rec.reasons.length > 0 && (
          // 신호들이 양옆에서 모여 행동 하나가 된다 (경고 여러 개 대신 행동 하나)
          <div className="merge">
            {rec.reasons.map((r, i) => (
              <span key={r} className="signal" style={{ '--i': i, '--from': i % 2 ? 1 : -1 } as React.CSSProperties}>
                {r}
              </span>
            ))}
            {/* 신호가 둘 이상일 때만: 여러 경고가 행동 하나로 묶였다는 표시 */}
            {rec.reasons.length > 1 && (
              <span className="merge-tail">
                <span className="merge-arrow">→</span>
                <span className="merge-one">행동 1개</span>
              </span>
            )}
          </div>
        )}
      </div>
      <EngineNetwork phase={phase} signals={signals} recommendationKey={rec?.issued_at ?? null} />
    </section>
  )
}
