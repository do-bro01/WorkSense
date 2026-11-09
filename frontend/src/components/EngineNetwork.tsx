import { useEffect, useRef } from 'react'
import type { Tone } from '../format'

// 판단 엔진(Context Engine)을 구 모양 네트워크로 그린다. 장식이 아니라 실제 상태를 보여준다.
// - 큰 노드 6개는 실제 신호(CO2·온도·습도·조도·자세·연속 착석)이고, 상태색으로 빛난다
// - 분석 중(데이터 대기, 자세 확인 중)이면 빠르게 돌고 흔들리다가, 판정이 안정되면 점점 느려진다
// - 권고가 나오면 문제가 된 노드에서 가운데로 빛이 모인다 ("경고 여러 개 → 행동 하나")
// - 끊김·일시정지면 흐려지고 거의 멈춘다
// 라이브러리 없이 Canvas 2D로 그린다. 초당 30프레임, 탭이 가려지면 멈추고, 움직임 줄이기면 한 장만 그린다.

export type EnginePhase = 'analyzing' | 'stable' | 'dim'

export interface EngineSignal {
  key: string
  label: string
  tone: Tone
  active: boolean // 활성 문제인가 (권고가 나오면 여기서 빛이 모인다)
}

interface Props {
  phase: EnginePhase
  signals: EngineSignal[]
  recommendationKey: string | null // 새 권고마다 바뀐다 (issued_at)
  size?: number
}

const N = 58
const SIGNAL_SLOTS = [4, 13, 22, 31, 40, 49] // 구 위에 고르게 퍼진 자리
const SPEED = { analyzing: 0.75, stable: 0.14, dim: 0.03 } // 초당 회전(rad)
const WOBBLE = { analyzing: 0.07, stable: 0.0, dim: 0.0 }
const FRAME_MS = 1000 / 30

interface P3 { x: number; y: number; z: number }

function fibonacciSphere(n: number): P3[] {
  const pts: P3[] = []
  const golden = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2
    const r = Math.sqrt(1 - y * y)
    const th = golden * i
    pts.push({ x: Math.cos(th) * r, y, z: Math.sin(th) * r })
  }
  return pts
}

function nearestEdges(pts: P3[], k: number): [number, number][] {
  const seen = new Set<string>()
  const edges: [number, number][] = []
  pts.forEach((p, i) => {
    pts
      .map((q, j) => ({ j, d: (p.x - q.x) ** 2 + (p.y - q.y) ** 2 + (p.z - q.z) ** 2 }))
      .filter((o) => o.j !== i)
      .sort((a, b) => a.d - b.d)
      .slice(0, k)
      .forEach(({ j }) => {
        const key = i < j ? `${i}-${j}` : `${j}-${i}`
        if (!seen.has(key)) {
          seen.add(key)
          edges.push([i, j])
        }
      })
  })
  return edges
}

const POINTS = fibonacciSphere(N)
const EDGES = nearestEdges(POINTS, 3)

function cssVar(el: Element, name: string): string {
  return getComputedStyle(el).getPropertyValue(name).trim() || '#888'
}

function withAlpha(color: string, a: number): string {
  // #rrggbb → rgba
  if (color.startsWith('#') && color.length === 7) {
    const n = parseInt(color.slice(1), 16)
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a.toFixed(3)})`
  }
  return color
}

export function EngineNetwork({ phase, signals, recommendationKey, size = 176 }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  // 그리기 루프는 한 번만 만들고, 최신 상태는 ref로 읽는다 (2초마다 다시 만들지 않게)
  const live = useRef({ phase, signals, recommendationKey, recAt: 0 })

  useEffect(() => {
    const prev = live.current
    live.current = {
      phase,
      signals,
      recommendationKey,
      recAt: recommendationKey && recommendationKey !== prev.recommendationKey ? performance.now() : prev.recAt,
    }
  }, [phase, signals, recommendationKey])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    canvas.width = size * dpr
    canvas.height = size * dpr
    ctx.scale(dpr, dpr)
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

    let angle = 0.6
    let speed = SPEED[live.current.phase]
    let wobble = WOBBLE[live.current.phase]
    let last = performance.now()
    let lastDraw = 0
    let frame = 0
    let colors = readColors()

    function readColors() {
      const root = document.documentElement
      return {
        line: cssVar(root, '--fresh-air'),
        ink: cssVar(root, '--ink-faint'),
        good: cssVar(root, '--good'),
        warn: cssVar(root, '--warn'),
        bad: cssVar(root, '--bad'),
        idle: cssVar(root, '--idle'),
        theme: root.dataset.theme,
      }
    }
    const toneColor = (t: Tone) => (t === 'good' ? colors.good : t === 'warn' ? colors.warn : t === 'bad' ? colors.bad : colors.idle)

    const draw = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000)
      last = now
      const { phase: ph, signals: sigs, recommendationKey: rec, recAt } = live.current
      if (document.documentElement.dataset.theme !== colors.theme) colors = readColors()

      // 상태가 바뀌면 속도와 흔들림을 바로 바꾸지 않고 서서히 따라간다 (분석 완료 → 점점 차분해짐)
      const ease = 1 - Math.exp(-dt * 1.4)
      speed += (SPEED[ph] - speed) * ease
      wobble += (WOBBLE[ph] - wobble) * ease
      angle += speed * dt

      const c = size / 2
      const R = size * 0.36
      const tilt = 0.42
      const dim = ph === 'dim' ? 0.35 : 1
      const t = now / 1000

      const proj = POINTS.map((p, i) => {
        const w = 1 + wobble * Math.sin(t * 2.3 + i * 1.7)
        const x0 = p.x * w
        const y0 = p.y * w
        const z0 = p.z * w
        const x1 = x0 * Math.cos(angle) + z0 * Math.sin(angle)
        const z1 = -x0 * Math.sin(angle) + z0 * Math.cos(angle)
        const y2 = y0 * Math.cos(tilt) - z1 * Math.sin(tilt)
        const z2 = y0 * Math.sin(tilt) + z1 * Math.cos(tilt)
        const s = 2.6 / (2.6 + z2)
        return { x: c + x1 * R * s, y: c + y2 * R * s, depth: (1 - z2) / 2, s }
      })

      ctx.clearRect(0, 0, size, size)

      // 선: 가까운 쪽이 진하다. 분석 중이면 몇 개가 깜빡인다
      ctx.lineWidth = 1
      EDGES.forEach(([a, b], k) => {
        const pa = proj[a]
        const pb = proj[b]
        const depth = (pa.depth + pb.depth) / 2
        const flicker = ph === 'analyzing' ? 0.55 + 0.45 * Math.sin(t * 6 + k * 2.1) : 1
        ctx.strokeStyle = withAlpha(colors.line, (0.05 + depth * 0.32) * flicker * dim)
        ctx.beginPath()
        ctx.moveTo(pa.x, pa.y)
        ctx.lineTo(pb.x, pb.y)
        ctx.stroke()
      })

      // 작은 점
      proj.forEach((p, i) => {
        if (SIGNAL_SLOTS.includes(i)) return
        ctx.fillStyle = withAlpha(colors.line, (0.18 + p.depth * 0.6) * dim)
        ctx.beginPath()
        ctx.arc(p.x, p.y, 1.2 + p.depth * 1.1, 0, Math.PI * 2)
        ctx.fill()
      })

      // 권고: 문제가 된 신호에서 가운데로 빛이 모인다 (2.4초마다 반복)
      if (rec && ph !== 'dim') {
        const since = (now - recAt) / 1000
        const k = (since % 2.4) / 1.2
        if (k <= 1) {
          sigs.forEach((sig, idx) => {
            if (!sig.active) return
            const p = proj[SIGNAL_SLOTS[idx]]
            const e = 1 - Math.pow(1 - k, 3)
            const x = p.x + (c - p.x) * e
            const y = p.y + (c - p.y) * e
            ctx.fillStyle = withAlpha(colors.bad, 0.9 * (1 - k * 0.6))
            ctx.beginPath()
            ctx.arc(x, y, 2.6, 0, Math.PI * 2)
            ctx.fill()
          })
        }
        const pulse = 0.5 + 0.5 * Math.sin(t * 4)
        ctx.fillStyle = withAlpha(colors.bad, 0.18 + pulse * 0.2)
        ctx.beginPath()
        ctx.arc(c, c, 9 + pulse * 3, 0, Math.PI * 2)
        ctx.fill()
        ctx.fillStyle = colors.bad
        ctx.beginPath()
        ctx.arc(c, c, 4, 0, Math.PI * 2)
        ctx.fill()
      }

      // 신호 노드: 상태색, 활성 문제는 크게 빛나고 이름이 보인다
      sigs.forEach((sig, idx) => {
        const p = proj[SIGNAL_SLOTS[idx]]
        const col = toneColor(sig.tone)
        const r = (sig.active ? 5 : 3.6) * (0.75 + p.s * 0.3)
        if (sig.active && ph !== 'dim') {
          ctx.fillStyle = withAlpha(col, 0.22)
          ctx.beginPath()
          ctx.arc(p.x, p.y, r + 5 + Math.sin(t * 3 + idx) * 1.5, 0, Math.PI * 2)
          ctx.fill()
        }
        ctx.fillStyle = withAlpha(col, (0.45 + p.depth * 0.55) * dim)
        ctx.beginPath()
        ctx.arc(p.x, p.y, r, 0, Math.PI * 2)
        ctx.fill()
        if (sig.active && p.depth > 0.35) {
          ctx.fillStyle = withAlpha(col, 0.95 * dim)
          ctx.font = '600 9px ui-monospace, Consolas, monospace'
          ctx.textAlign = 'center'
          ctx.fillText(sig.label, p.x, p.y - r - 5)
        }
      })
    }

    const loop = (now: number) => {
      frame = requestAnimationFrame(loop)
      if (document.hidden || now - lastDraw < FRAME_MS) return
      lastDraw = now
      draw(now)
    }
    if (reduce) {
      speed = 0
      wobble = 0
      draw(performance.now())
      // 움직임 줄이기: 상태가 바뀔 때만 다시 그린다
      const timer = setInterval(() => draw(performance.now()), 2000)
      return () => clearInterval(timer)
    }
    frame = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(frame)
  }, [size])

  const label = phase === 'analyzing' ? '분석 중' : phase === 'stable' ? '판정 안정' : '대기'
  return (
    <figure className={`engine ${phase}`}>
      <canvas ref={canvasRef} style={{ width: size, height: size }} role="img" aria-label={`판단 엔진 상태: ${label}`} />
      <figcaption>
        <span className="engine-dot" />
        {label}
      </figcaption>
    </figure>
  )
}
