import type { ContextOut } from '../types'
import { clockText, label, minutesText, num, toneOf } from '../format'

function Row({ k, v, state }: { k: string; v: string; state?: string | null }) {
  return (
    <div className="row">
      <span className="k">{k}</span>
      <span className="v">
        {v}
        {state !== undefined && <span className={`chip ${toneOf(state)}`}>{label(state)}</span>}
      </span>
    </div>
  )
}

export function EnvironmentCard({ context }: { context: ContextOut }) {
  const e = context.environment
  return (
    <section className="card">
      <h2>환경</h2>
      <Row k="CO2" v={`${num(e.co2_ppm)} ppm`} state={e.co2_state} />
      <Row k="온도" v={`${num(e.temperature_c, 1)} °C`} state={e.temperature_state} />
      <Row k="습도" v={`${num(e.humidity_pct)} %`} state={e.humidity_state} />
      <Row k="조도" v={`${num(e.illuminance_lux)} lux`} state={e.light_state} />
    </section>
  )
}

export function PostureCard({ context }: { context: ContextOut }) {
  const p = context.posture
  const f = p.features
  return (
    <section className="card">
      <h2>자세</h2>
      <p className={`state ${toneOf(p.state)}`}>● {label(p.state)}</p>
      <Row k="화면 접근도" v={f ? `${Math.round(f.face_scale_ratio * 100)} %` : '-'} />
      <Row k="고개 숙임 (기준 대비)" v={f ? `${num(f.head_pitch_delta_deg, 1)}°` : '-'} />
      <Row k="나쁜 자세 누적" v={minutesText(p.bad_minutes)} />
    </section>
  )
}

export function WorkTimeCard({ context }: { context: ContextOut }) {
  const s = context.session
  return (
    <section className="card">
      <h2>작업 시간</h2>
      {s.active ? (
        <>
          <p className="timer">{clockText(s.work_minutes)}</p>
          <p className="cap">{s.on_break ? '휴식 중' : '이번 세션 작업 시간 (휴식 제외)'}</p>
          <Row k="연속 착석" v={minutesText(s.sitting_minutes)} />
          <Row k="휴식" v={`${s.break_count}회`} />
        </>
      ) : (
        <p className="cap empty">자리에 앉으면 세션이 시작됩니다.</p>
      )}
    </section>
  )
}
