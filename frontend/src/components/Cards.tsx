import type { ConnectionView, ContextOut } from '../types'
import { clockText, label, minutesText, num, timeText, toneOf } from '../format'
import { useTween } from '../useTween'
import { CLASS_LABELS } from '../live/types'

// 판정 기준 (서버 설정과 같다): backend/config/environment.yaml, posture.yaml, context.yaml
const CO2_CAUTION = 1000
const CO2_VENTILATE = 1500
const CO2_SCALE = 2000
const HEAD_TOP_LIMIT = 1.15 // posture.yaml head_top_ratio_max
const SITTING_CAUTION = 50
const SITTING_WARNING = 100

const TONE_VAR: Record<string, string> = { good: 'var(--good)', warn: 'var(--warn)', bad: 'var(--bad)', muted: 'var(--idle)' }

function Row({ k, v, state }: { k: string; v: string; state?: string | null }) {
  return (
    <div className="row">
      <span className="k">{k}</span>
      <span className="v">
        {v}
        {state && <span className={`chip ${toneOf(state)}`}>{label(state)}</span>}
      </span>
    </div>
  )
}

// 연결이 끊기면 마지막 값이 남아 있어도 정상처럼 보이지 않게 알린다.
function Disconnected({ conn, what, replay }: { conn: ConnectionView; what: string; replay: boolean }) {
  if (conn.connected) return null
  let text = `${what} 데이터를 아직 받지 못했습니다`
  if (conn.last_seen) text = replay ? `재생 끝 · 마지막 기록 ${timeText(conn.last_seen)}` : `${what} 연결 끊김 · 마지막 수신 ${timeText(conn.last_seen)}`
  return <p className="disconnected">{text}</p>
}

export function EnvironmentCard({ context }: { context: ContextOut }) {
  const e = context.environment
  const live = context.connections.sensor.connected
  const replay = context.mode.replay_speed != null
  // 센서는 연결돼 있는데 값이 비어 있으면 (CO2 예열 중, 읽기 실패) 상태 대신 '측정 중'
  const st = (value: number | null, state: string | null) => (value == null ? (live ? 'measuring' : null) : state)
  const co2 = useTween(e.co2_ppm)
  const co2State = st(e.co2_ppm, e.co2_state)
  const fill = co2 == null ? 0 : Math.min(1, co2 / CO2_SCALE)
  return (
    <section className="card rise" style={{ '--i': 1 } as React.CSSProperties}>
      <h2>환경</h2>
      <Disconnected conn={context.connections.sensor} what="센서" replay={replay} />
      <p className="hero">
        {co2 == null ? '-' : Math.round(co2).toLocaleString('ko-KR')}
        <span className="unit">ppm CO2</span>
      </p>
      <p className="hero-meta">
        {co2State ? <span className={`chip ${toneOf(co2State)}`} style={{ marginLeft: 0 }}>{label(co2State)}</span> : <span>-</span>}
      </p>
      {/* 주의(1000)·환기 권장(1500) 구간을 깔고 지금 값까지 채운다 */}
      <div className="gauge" style={{ '--tone': TONE_VAR[toneOf(e.co2_state)] } as React.CSSProperties}>
        <span className="gauge-zone" style={{ left: `${(CO2_CAUTION / CO2_SCALE) * 100}%`, right: `${100 - (CO2_VENTILATE / CO2_SCALE) * 100}%`, background: 'var(--zone-caution)' }} />
        <span className="gauge-zone" style={{ left: `${(CO2_VENTILATE / CO2_SCALE) * 100}%`, right: 0, background: 'var(--zone-ventilate)' }} />
        <span className="gauge-fill" style={{ transform: `scaleX(${fill})` }} />
      </div>
      <div className="gauge-ticks">
        <span>0</span>
        <span>1000</span>
        <span>1500</span>
        <span>2000</span>
      </div>
      <Row k="온도" v={`${num(e.temperature_c, 1)} °C`} state={st(e.temperature_c, e.temperature_state)} />
      <Row k="습도" v={`${num(e.humidity_pct)} %`} state={st(e.humidity_pct, e.humidity_state)} />
      <Row k="조도" v={`${num(e.illuminance_lux)} lux`} state={st(e.illuminance_lux, e.light_state)} />
    </section>
  )
}

/** 기준 대비 비율 → "+28 %" / "-24 %" */
function signedPercent(ratio: number): string {
  const d = Math.round((ratio - 1) * 100)
  return `${d > 0 ? '+' : ''}${d} %`
}

/** 대시보드 큰 글자용 짧은 자세 이름 */
const NOW_LABELS: Record<string, string> = { good: '바른 자세', closer: '다가가기', neck_forward: '거북목', looking_down: '아래 보기' }
const NOW_TONE: Record<string, string> = { good: 'good', closer: 'good', neck_forward: 'bad', looking_down: 'warn' }

function clock(sec: number): string {
  const s = Math.max(0, Math.round(sec))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** 경고 단계 한 줄: "거북목 0:45 이어짐 · 1:00에 BAD" */
function stageText(p: ContextOut['posture']): string | null {
  const streak = p.bad_streak_sec ?? 0
  if (streak <= 0) return null
  const name = NOW_LABELS[p.bad_kind ?? ''] ?? '나쁜 자세'
  const head = `${name} ${clock(streak)} 이어짐`
  if (p.state === 'bad' || p.bad_after_sec == null || p.warning_after_sec == null) return head
  const next = p.state === 'warning' ? `${clock(p.bad_after_sec)}에 BAD` : `${clock(p.warning_after_sec)}에 WARNING`
  return `${head} · ${next}`
}

export function PostureCard({ context }: { context: ContextOut }) {
  const p = context.posture
  const f = p.features
  const tone = toneOf(p.state)
  // 학습한 모델이 있으면 큰 글자는 지금 자세(2초마다 바로 바뀜), 경고 단계는 그 아래 한 줄로 (2026-11-24)
  const now = p.kind && p.state !== 'unknown' ? p.kind : null
  const stage = stageText(p)
  const headTop = useTween(f?.head_top_ratio ?? null)
  // 머리 높이 계기: 기준선(30% 높이)에서 내려간 만큼 표시가 내려간다. 기준 +40%가 바닥
  const drop = headTop == null ? 0 : Math.max(-0.3, Math.min(0.4, headTop - 1))
  const meterPx = 120
  const offset = (drop / 0.4) * meterPx * 0.62
  return (
    <section className="card rise" style={{ '--i': 2 } as React.CSSProperties}>
      <h2>자세</h2>
      <Disconnected conn={context.connections.camera} what="카메라" replay={context.mode.replay_speed != null} />
      <div className="posture-body">
        <div>
          {now ? (
            <>
              <p key={now} className={`state ${NOW_TONE[now] ?? 'muted'} flash`}>{NOW_LABELS[now] ?? CLASS_LABELS[now]}</p>
              <p className="posture-stage">
                <span>경고 단계</span>
                <span className={`chip ${tone}`}>{label(p.state)}</span>
                {stage && <span className="stage-time">{stage}</span>}
              </p>
            </>
          ) : (
            <>
              {/* 상태가 바뀔 때마다 key가 바뀌어 한 번 반짝인다 */}
              <p key={p.state} className={`state ${tone} flash`}>{label(p.state)}</p>
              {stage && <p className="posture-kind">{stage}</p>}
            </>
          )}
          <div style={{ marginTop: 12 }}>
            {/* 판정의 주 기준. 목을 빼거나 숙이면 머리가 화면에서 내려간다 */}
            <Row k="머리 내려감 (기준 대비)" v={f ? signedPercent(f.head_top_ratio) : '-'} />
            <Row k="고개 숙임 (기준 대비)" v={f ? `${num(f.head_pitch_delta_deg, 1)}°` : '-'} />
            <Row k="화면 접근도" v={f ? `${Math.round(f.face_scale_ratio * 100)} %` : '-'} />
            <Row k="나쁜 자세 누적" v={minutesText(p.bad_minutes)} />
            {(p.looking_down_minutes ?? 0) > 0 && <Row k="아래 보기 이어짐" v={minutesText(p.looking_down_minutes ?? 0)} />}
          </div>
        </div>
        <div
          className="head-meter"
          title="머리 높이: 회색 선이 바른 자세, 점선을 넘어 내려가면 나쁜 자세로 봅니다"
          style={{ '--tone': TONE_VAR[tone] } as React.CSSProperties}
        >
          <span className="base" />
          <span className="limit" style={{ top: `calc(30% + ${((HEAD_TOP_LIMIT - 1) / 0.4) * meterPx * 0.62}px)` }} />
          <span className="head" style={{ transform: `translateY(${offset}px)`, opacity: f ? 1 : 0.25 }} />
          <span className="cap-label">머리</span>
        </div>
      </div>
    </section>
  )
}

export function WorkTimeCard({ context }: { context: ContextOut }) {
  const s = context.session
  const work = useTween(s.active ? s.work_minutes : null)
  const sitting = s.sitting_minutes
  const sitTone = sitting >= SITTING_WARNING ? 'var(--bad)' : sitting >= SITTING_CAUTION ? 'var(--warn)' : 'var(--fresh-air)'
  return (
    <section className="card rise" style={{ '--i': 3 } as React.CSSProperties}>
      <h2>작업 시간</h2>
      {s.active ? (
        <>
          <p className="timer">{clockText(work ?? s.work_minutes)}</p>
          <p className="cap">{s.on_break ? '휴식 중' : '이번 세션 작업 시간 (휴식 제외)'}</p>
          {/* 연속 착석: 50분 주의, 100분이면 쉬라는 권고 */}
          <div className="sit-bar" style={{ '--tone': sitTone } as React.CSSProperties}>
            <span className="fill" style={{ transform: `scaleX(${Math.min(1, sitting / SITTING_WARNING)})` }} />
            <span className="mark" style={{ left: `${(SITTING_CAUTION / SITTING_WARNING) * 100}%` }} />
          </div>
          <div className="sit-legend">
            <span>연속 착석</span>
            <span>50분</span>
            <span>100분</span>
          </div>
          <Row k="연속 착석" v={minutesText(sitting)} />
          <Row k="휴식" v={`${s.break_count}회`} />
        </>
      ) : (
        <p className="cap empty">자리에 앉으면 세션이 시작됩니다.</p>
      )}
    </section>
  )
}
