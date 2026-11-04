import type { ConnectionView, ContextOut } from '../types'
import { clockText, label, minutesText, num, timeText, toneOf } from '../format'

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
function Disconnected({ conn, what }: { conn: ConnectionView; what: string }) {
  if (conn.connected) return null
  return (
    <p className="disconnected">
      {conn.last_seen ? `${what} 연결 끊김 · 마지막 수신 ${timeText(conn.last_seen)}` : `${what} 데이터를 아직 받지 못했습니다`}
    </p>
  )
}

export function EnvironmentCard({ context }: { context: ContextOut }) {
  const e = context.environment
  const live = context.connections.sensor.connected
  // 센서는 연결돼 있는데 값이 비어 있으면 (CO2 예열 중, 읽기 실패) 상태 대신 '측정 중'
  const st = (value: number | null, state: string | null) => (value == null ? (live ? 'measuring' : null) : state)
  return (
    <section className="card">
      <h2>환경</h2>
      <Disconnected conn={context.connections.sensor} what="센서" />
      <Row k="CO2" v={`${num(e.co2_ppm)} ppm`} state={st(e.co2_ppm, e.co2_state)} />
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

export function PostureCard({ context }: { context: ContextOut }) {
  const p = context.posture
  const f = p.features
  return (
    <section className="card">
      <h2>자세</h2>
      <Disconnected conn={context.connections.camera} what="카메라" />
      <p className={`state ${toneOf(p.state)}`}>● {label(p.state)}</p>
      {/* 판정의 주 기준. 목을 빼거나 숙이면 머리가 화면에서 내려간다 */}
      <Row k="머리 내려감 (기준 대비)" v={f ? signedPercent(f.head_top_ratio) : '-'} />
      <Row k="고개 숙임 (기준 대비)" v={f ? `${num(f.head_pitch_delta_deg, 1)}°` : '-'} />
      <Row k="화면 접근도" v={f ? `${Math.round(f.face_scale_ratio * 100)} %` : '-'} />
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
