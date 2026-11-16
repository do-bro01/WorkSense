import { useEffect, useRef } from 'react'
import type { LiveFrame, LiveHello } from './types'
import { frameTone } from './judge'

const FOREHEAD = 10
const FACE_A = 234
const FACE_B = 454
const CHIN = 152
// MediaPipe Pose 33점 번호. 목 점은 따로 없어서 두 어깨의 가운데(목 밑동)로 둔다
const SHOULDERS = [11, 12]
const EARS: [number, number][] = [
  [7, 11], // 왼쪽 귀 → 왼쪽 어깨 (목 옆선)
  [8, 12],
]
const LIMBS: [number, number][] = [
  [11, 13], // 어깨 → 팔꿈치
  [13, 15], // 팔꿈치 → 손목
  [12, 14],
  [14, 16],
  [11, 23], // 어깨 → 골반
  [12, 24],
  [23, 24],
]
const MIN_VISIBILITY = 0.5

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888'
}

function signed(n: number, digits = 0): string {
  const v = n.toFixed(digits)
  return n > 0 ? `+${v}` : v
}

/**
 * 자세 분석이 보고 있는 모습. 거울처럼 좌우를 뒤집어 그린다.
 * - 얼굴 점 전체(흐리게), 얼굴 윤곽·눈·입 선, 이마 끝 점
 * - 상체 (어깨가 보일 때): 목 점(두 어깨의 가운데)과 목선(목 → 턱), 쇄골선(목 → 양 어깨), 목 옆선(귀 → 어깨),
 *   보이면 팔(팔꿈치·손목)과 몸통(골반)
 * - 기준 자세: 기준 이마선(가로), 기준 얼굴 윤곽(지금 윤곽을 기준 높이·크기로 옮긴 점선), 기준 어깨선
 *   기준 점 좌표는 저장하지 않으므로 위치와 크기만 맞춘 근사다
 * - 변화량: 이마 높이 %, 고개 각도, 목 길이 % (어깨가 보일 때. 코–어깨 중점 거리, features.neck_ratio)
 */
export function LiveCanvas({ hello, frame, showVideo }: { hello: LiveHello | null; frame: LiveFrame | null; showVideo: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null)
  const imgRef = useRef<HTMLImageElement | null>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const draw = () => paint(canvas, hello, frame, showVideo ? imgRef.current : null)
    if (showVideo && frame?.jpeg) {
      const img = new Image()
      img.onload = () => {
        imgRef.current = img
        draw()
      }
      img.src = `data:image/jpeg;base64,${frame.jpeg}`
    } else {
      if (!showVideo) imgRef.current = null
      draw()
    }
  }, [hello, frame, showVideo])

  // 창 크기가 바뀌면 다시 그린다
  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ro = new ResizeObserver(() => paint(canvas, hello, frame, showVideo ? imgRef.current : null))
    ro.observe(canvas)
    return () => ro.disconnect()
  }, [hello, frame, showVideo])

  return <canvas ref={ref} className="live-canvas" aria-label="자세 인식 화면: 얼굴·목·어깨의 점과 선, 기준 자세 윤곽" role="img" />
}

function paint(canvas: HTMLCanvasElement, hello: LiveHello | null, frame: LiveFrame | null, img: HTMLImageElement | null) {
  const dpr = window.devicePixelRatio || 1
  const cssW = canvas.clientWidth || 640
  const aspect = frame?.image ? frame.image.h / frame.image.w : 3 / 4
  const cssH = Math.round(cssW * aspect)
  if (canvas.width !== Math.round(cssW * dpr) || canvas.height !== Math.round(cssH * dpr)) {
    canvas.width = Math.round(cssW * dpr)
    canvas.height = Math.round(cssH * dpr)
  }
  canvas.style.height = `${cssH}px`
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  const W = cssW
  const H = cssH
  const X = (x: number) => (1 - x) * W // 거울
  const Y = (y: number) => y * H

  ctx.clearRect(0, 0, W, H)
  ctx.fillStyle = cssVar('--well')
  ctx.fillRect(0, 0, W, H)
  if (img) {
    ctx.save()
    ctx.translate(W, 0)
    ctx.scale(-1, 1)
    ctx.drawImage(img, 0, 0, W, H)
    ctx.restore()
    ctx.fillStyle = 'rgba(0,0,0,0.25)' // 점이 잘 보이도록 영상을 조금 어둡게
    ctx.fillRect(0, 0, W, H)
  }
  if (!frame?.face) return

  const tone = frameTone(frame)
  const toneColor = cssVar(tone === 'bad' ? '--bad' : tone === 'warn' ? '--warn' : tone === 'good' ? '--good' : '--idle')
  const ink = img ? '#e9eff5' : cssVar('--ink-soft')
  const faint = img ? 'rgba(233,239,245,0.75)' : cssVar('--ink-faint')
  const face = frame.face
  const pose = frame.pose
  const baseline = frame.baseline ?? hello?.baseline ?? null
  const conns = hello?.connections ?? {}
  const fontStack = getComputedStyle(document.documentElement).fontFamily
  ctx.font = `600 12px ${fontStack}`

  // 기준 자세 (점선)
  const foreheadY = face[FOREHEAD][1]
  if (baseline) {
    ctx.save()
    ctx.setLineDash([5, 4])
    ctx.strokeStyle = faint
    ctx.lineWidth = 1.2
    ctx.beginPath()
    ctx.moveTo(0, Y(baseline.head_top))
    ctx.lineTo(W, Y(baseline.head_top))
    ctx.stroke()
    ctx.fillStyle = faint
    ctx.fillText('기준 이마선', 8, Y(baseline.head_top) - 6)

    // 기준 얼굴 윤곽: 지금 윤곽을 기준 이마 높이·기준 얼굴 크기로 옮긴다
    const width = Math.abs(face[FACE_B][0] - face[FACE_A][0])
    if (width > 0 && conns.face_oval) {
      const s = baseline.face_scale / width
      const cx = (face[FACE_A][0] + face[FACE_B][0]) / 2
      const gx = (x: number) => X(cx + (x - cx) * s)
      const gy = (y: number) => Y(baseline.head_top + (y - foreheadY) * s)
      ctx.beginPath()
      for (const [a, b] of conns.face_oval) {
        ctx.moveTo(gx(face[a][0]), gy(face[a][1]))
        ctx.lineTo(gx(face[b][0]), gy(face[b][1]))
      }
      ctx.stroke()
    }
    if (baseline.shoulder_height != null && pose && shouldersVisible(pose)) {
      ctx.beginPath()
      ctx.moveTo(X(pose[11][0]), Y(baseline.shoulder_height))
      ctx.lineTo(X(pose[12][0]), Y(baseline.shoulder_height))
      ctx.stroke()
    }
    ctx.restore()
  }

  // 얼굴 점 전체 (흐리게)
  ctx.fillStyle = ink
  ctx.globalAlpha = 0.35
  for (const p of face) ctx.fillRect(X(p[0]) - 0.75, Y(p[1]) - 0.75, 1.5, 1.5)
  ctx.globalAlpha = 1

  // 윤곽·눈·입 선
  ctx.strokeStyle = toneColor
  ctx.lineWidth = 1.6
  ctx.beginPath()
  for (const [key, pairs] of Object.entries(conns)) {
    if (key === 'shoulders') continue
    for (const [a, b] of pairs) {
      if (!face[a] || !face[b]) continue
      ctx.moveTo(X(face[a][0]), Y(face[a][1]))
      ctx.lineTo(X(face[b][0]), Y(face[b][1]))
    }
  }
  ctx.stroke()

  // 상체: 목·어깨·(보이면) 팔과 몸통
  if (pose && shouldersVisible(pose)) {
    const seen = (i: number) => pose[i] != null && pose[i][3] >= MIN_VISIBILITY
    const P = (i: number): [number, number] => [X(pose[i][0]), Y(pose[i][1])]
    const neck: [number, number] = [(P(11)[0] + P(12)[0]) / 2, (P(11)[1] + P(12)[1]) / 2]
    const chin: [number, number] = [X(face[CHIN][0]), Y(face[CHIN][1])]
    const seg = (a: [number, number], b: [number, number]) => {
      ctx.moveTo(a[0], a[1])
      ctx.lineTo(b[0], b[1])
    }

    // 팔·몸통 (보이는 것만)
    ctx.strokeStyle = toneColor
    ctx.globalAlpha = 0.7
    ctx.lineWidth = 2.5
    ctx.beginPath()
    for (const [a, b] of LIMBS) if (seen(a) && seen(b)) seg(P(a), P(b))
    ctx.stroke()

    // 목 옆선 (귀 → 어깨)
    ctx.globalAlpha = 0.55
    ctx.lineWidth = 1.5
    ctx.beginPath()
    for (const [ear, sh] of EARS) if (seen(ear)) seg(P(ear), P(sh))
    ctx.stroke()
    ctx.globalAlpha = 1

    // 쇄골선 (목 → 양 어깨)과 목선 (목 → 턱)
    ctx.lineWidth = 3
    ctx.beginPath()
    seg(neck, P(11))
    seg(neck, P(12))
    seg(neck, chin)
    ctx.stroke()

    ctx.fillStyle = toneColor
    for (const [a, b] of LIMBS) for (const i of [a, b]) if (i < 23 && seen(i) && !SHOULDERS.includes(i)) dot(ctx, ...P(i), 4)
    for (const [ear] of EARS) if (seen(ear)) dot(ctx, ...P(ear), 3.5)
    for (const i of SHOULDERS) dot(ctx, ...P(i), 5.5)
    // 목 점: 테두리를 둘러 다른 점보다 눈에 띄게
    ctx.beginPath()
    ctx.arc(neck[0], neck[1], 6.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.lineWidth = 2
    ctx.strokeStyle = img ? 'rgba(0,0,0,0.6)' : cssVar('--panel')
    ctx.stroke()
    ctx.fillStyle = ink
    ctx.font = `600 11px ${fontStack}`
    ctx.fillText('목', neck[0] + 10, neck[1] - 8)
    ctx.font = `600 12px ${fontStack}`
  }

  // 이마 끝 점과 지금 이마선
  ctx.fillStyle = toneColor
  dot(ctx, X(face[FOREHEAD][0]), Y(foreheadY), 5)
  if (baseline) {
    ctx.save()
    ctx.setLineDash([2, 3])
    ctx.strokeStyle = toneColor
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(0, Y(foreheadY))
    ctx.lineTo(W, Y(foreheadY))
    ctx.stroke()
    ctx.restore()
  }

  // 변화량
  const f = frame.features
  if (f) {
    const lines = [`이마 ${signed((f.head_top_ratio - 1) * 100)}%`, `고개 ${signed(f.head_pitch_delta_deg)}°`]
    if (f.neck_ratio != null) lines.push(`목 길이 ${signed((f.neck_ratio - 1) * 100)}%`)
    ctx.font = `700 13px ${fontStack}`
    lines.forEach((t, i) => {
      const y = 22 + i * 20
      const w = ctx.measureText(t).width
      ctx.fillStyle = img ? 'rgba(0,0,0,0.45)' : cssVar('--panel')
      ctx.fillRect(W - w - 20, y - 14, w + 12, 19)
      ctx.fillStyle = toneColor
      ctx.fillText(t, W - w - 14, y)
    })
  }
}

function shouldersVisible(pose: [number, number, number, number][]): boolean {
  return SHOULDERS.every((i) => pose[i] && pose[i][3] >= MIN_VISIBILITY)
}

function dot(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath()
  ctx.arc(x, y, r, 0, Math.PI * 2)
  ctx.fill()
}
