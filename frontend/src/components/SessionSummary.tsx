import type { ContextOut, InterventionSummary } from '../types'
import { minutesText, num } from '../format'

export function SessionSummary({ context, summary }: { context: ContextOut; summary: InterventionSummary | null }) {
  const s = context.session
  const o = summary?.overall
  return (
    <section className="card rise" style={{ '--i': 5 } as React.CSSProperties}>
      <h2>세션 요약</h2>
      <div className="row">
        <span className="k">총 작업 시간</span>
        <span className="v">{s.active ? minutesText(s.work_minutes) : '-'}</span>
      </div>
      <div className="row">
        <span className="k">WARNING / BAD 자세</span>
        <span className="v">
          {minutesText(s.warning_posture_minutes)} / {minutesText(s.bad_posture_minutes)}
        </span>
      </div>
      <div className="row">
        <span className="k">평균 / 최대 CO2</span>
        <span className="v">
          {num(s.avg_co2_ppm)} / {num(s.max_co2_ppm)} ppm
        </span>
      </div>
      <div className="row">
        <span className="k">평균 온도</span>
        <span className="v">{num(s.avg_temperature_c, 1)} °C</span>
      </div>
      <div className="row">
        <span className="k">최근 24시간 권고 / 따름</span>
        <span className="v">{o ? `${o.total}회 / ${o.followed}회` : '-'}</span>
      </div>
    </section>
  )
}
