// 최근 기록을 SVG 선 그래프로 그린다. 차트 라이브러리를 쓰지 않는다.
// 단위가 다른 지표는 한 축에 겹치지 않고 위아래 칸으로 나눈다 (기획서 그림 2).

export interface Series {
  label: string
  unit: string
  color: string
  points: { t: number; v: number }[] // t: 밀리초
}

// 점 사이가 이보다 벌어지면 선을 끊는다 (자리 비움, 센서 끊김). 서버의 max_gap_sec(90초)와 같다
const GAP_MS = 90_000

const W = 600
const H = 120
const PAD = { left: 46, right: 10, top: 10, bottom: 22 }

function niceRange(values: number[]): [number, number] {
  let lo = Math.min(...values)
  let hi = Math.max(...values)
  if (hi - lo < 1e-9) {
    lo -= 1
    hi += 1
  }
  const pad = (hi - lo) * 0.15
  return [lo - pad, hi + pad]
}

function hhmm(t: number): string {
  const d = new Date(t)
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function Panel({ series, start, end }: { series: Series; start: number; end: number }) {
  const pts = series.points.filter((p) => p.t >= start && p.t <= end)
  if (pts.length < 2) {
    return (
      <div className="panel">
        <p className="panel-title" style={{ color: series.color }}>
          {series.label} ({series.unit})
        </p>
        <p className="panel-empty">아직 기록이 충분하지 않습니다.</p>
      </div>
    )
  }
  const [lo, hi] = niceRange(pts.map((p) => p.v))
  const x = (t: number) => PAD.left + ((t - start) / (end - start)) * (W - PAD.left - PAD.right)
  const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom)
  // 데이터가 빈 구간을 이어 그리면 그 사이에도 값이 있었던 것처럼 보여서, 새 선(M)으로 시작한다
  const path = pts
    .map((p, i) => `${i === 0 || p.t - pts[i - 1].t > GAP_MS ? 'M' : 'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`)
    .join(' ')
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((r) => start + r * (end - start))
  const yTicks = [lo + (hi - lo) * 0.15, (lo + hi) / 2, hi - (hi - lo) * 0.15]

  return (
    <div className="panel">
      <p className="panel-title" style={{ color: series.color }}>
        {series.label} ({series.unit})
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${series.label} 추세`}>
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} className="grid-line" />
            <text x={PAD.left - 6} y={y(v) + 4} className="axis" textAnchor="end">
              {Math.round(v).toLocaleString('ko-KR')}
            </text>
          </g>
        ))}
        {ticks.map((t, i) => (
          // 양 끝 눈금은 안쪽으로 붙여 잘리지 않게 한다
          <text key={t} x={x(t)} y={H - 6} className="axis" textAnchor={i === 0 ? 'start' : i === ticks.length - 1 ? 'end' : 'middle'}>
            {hhmm(t)}
          </text>
        ))}
        <path d={path} fill="none" stroke={series.color} strokeWidth={2.2} />
      </svg>
    </div>
  )
}

export function TrendChart({ series, minutes, now }: { series: Series[]; minutes: number; now: number }) {
  const start = now - minutes * 60_000
  return (
    <section className="card">
      <h2>최근 {minutes}분 추세</h2>
      {series.map((s) => (
        <Panel key={s.label} series={s} start={start} end={now} />
      ))}
    </section>
  )
}
