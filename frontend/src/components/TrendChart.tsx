// 최근 기록을 SVG 선 그래프로 그린다. 차트 라이브러리를 쓰지 않는다.
// 단위가 다른 지표는 한 축에 겹치지 않고 위아래 칸으로 나눈다 (기획서 그림 2).

export interface Series {
  label: string
  unit: string
  color: string
  points: { t: number; v: number }[] // t: 밀리초
  bands?: { from: number; to?: number; fill: string; label: string }[] // 판정 구간 (예: CO2 주의 1000~1500)
  minSpan?: number // 축의 최소 범위. 정상 범위의 작은 흔들림이 급등처럼 보이지 않게 한다
}

// 점 사이가 이보다 벌어지면 선을 끊는다 (자리 비움, 센서 끊김). 서버의 max_gap_sec(90초)와 같다
const GAP_MS = 90_000

const W = 600
const H = 120
const PAD = { left: 46, right: 10, top: 10, bottom: 22 }

function niceRange(values: number[], minSpan = 0): [number, number] {
  let lo = Math.min(...values)
  let hi = Math.max(...values)
  const span = Math.max(hi - lo, minSpan, 2)
  if (hi - lo < span) {
    const mid = (hi + lo) / 2
    lo = mid - span / 2
    hi = mid + span / 2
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
  // 구간 경계가 보이도록 축 범위에 경계값도 넣는다 (값이 가까울 때만)
  const values = pts.map((p) => p.v)
  const near = (series.bands ?? []).map((b) => b.from).filter((v) => v <= Math.max(...values) * 1.25)
  const [lo, hi] = niceRange([...values, ...near], series.minSpan)
  const x = (t: number) => PAD.left + ((t - start) / (end - start)) * (W - PAD.left - PAD.right)
  const y = (v: number) => PAD.top + (1 - (v - lo) / (hi - lo)) * (H - PAD.top - PAD.bottom)
  // 데이터가 빈 구간을 이어 그리면 그 사이에도 값이 있었던 것처럼 보여서, 새 선(M)으로 시작한다
  const path = pts
    .map((p, i) => `${i === 0 || p.t - pts[i - 1].t > GAP_MS ? 'M' : 'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`)
    .join(' ')
  const lastPt = pts[pts.length - 1]
  const floor = H - PAD.bottom
  // 선 아래 옅은 면 (끊긴 구간마다 따로)
  const areas: string[] = []
  let seg: typeof pts = []
  pts.forEach((p, i) => {
    if (i > 0 && p.t - pts[i - 1].t > GAP_MS) {
      areas.push(areaPath(seg))
      seg = []
    }
    seg.push(p)
  })
  areas.push(areaPath(seg))
  function areaPath(s: typeof pts): string {
    if (s.length < 2) return ''
    const top = s.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(' ')
    return `${top} L${x(s[s.length - 1].t).toFixed(1)},${floor} L${x(s[0].t).toFixed(1)},${floor} Z`
  }
  const clampY = (v: number) => Math.max(PAD.top, Math.min(floor, y(v)))
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((r) => start + r * (end - start))
  const yTicks = [lo + (hi - lo) * 0.15, (lo + hi) / 2, hi - (hi - lo) * 0.15]

  return (
    <div className="panel">
      <p className="panel-title" style={{ color: series.color }}>
        {series.label} ({series.unit})
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${series.label} 추세`}>
        {(series.bands ?? []).map((b) => {
          const top = clampY(b.to ?? hi)
          const bottom = clampY(b.from)
          if (bottom - top < 1) return null
          return (
            <g key={b.label}>
              <rect x={PAD.left} y={top} width={W - PAD.left - PAD.right} height={bottom - top} fill={b.fill} />
              {/* 띠가 좁으면 이름이 옆 띠와 겹치므로 넣지 않는다 */}
              {bottom - top >= 14 && (
                <text x={W - PAD.right - 4} y={bottom - 4} className="zone-label" textAnchor="end">
                  {b.label}
                </text>
              )}
            </g>
          )
        })}
        {yTicks.map((v) => (
          <g key={v}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} className="grid-line" />
            <text x={PAD.left - 6} y={y(v) + 4} className="axis" textAnchor="end">
              {(Math.round(v) || 0).toLocaleString('ko-KR')}
            </text>
          </g>
        ))}
        {ticks.map((t, i) => (
          // 양 끝 눈금은 안쪽으로 붙여 잘리지 않게 한다
          <text key={t} x={x(t)} y={H - 6} className="axis" textAnchor={i === 0 ? 'start' : i === ticks.length - 1 ? 'end' : 'middle'}>
            {hhmm(t)}
          </text>
        ))}
        {areas.map((d, i) => d && <path key={i} d={d} className="trend-area" fill={series.color} />)}
        {/* 처음 그릴 때만 왼쪽에서 오른쪽으로 그려진다 (pathLength=1로 길이를 맞춘다) */}
        <path d={path} pathLength={1} className="trend-line draw" stroke={series.color} />
        {/* 지금 값: 끝점에서 퍼지는 표시 */}
        <circle cx={x(lastPt.t)} cy={y(lastPt.v)} r={3.5} fill={series.color} className="trend-now" />
        <circle cx={x(lastPt.t)} cy={y(lastPt.v)} r={3} fill={series.color} />
      </svg>
    </div>
  )
}

export function TrendChart({ series, minutes, now }: { series: Series[]; minutes: number; now: number }) {
  const start = now - minutes * 60_000
  return (
    <section className="card rise" style={{ '--i': 4 } as React.CSSProperties}>
      <h2>최근 {minutes}분 추세</h2>
      {series.map((s) => (
        <Panel key={s.label} series={s} start={start} end={now} />
      ))}
    </section>
  )
}
