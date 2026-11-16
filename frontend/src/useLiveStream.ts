import { useEffect, useState } from 'react'
import type { CalibrationEvent, LiveFrame, LiveHello } from './live/types'

export const LIVE_BASE = '/posture-live' // vite 프록시 → 자세 분석 프로세스 127.0.0.1:8001
const RECONNECT_MS = 3000

export type LiveConnection = 'connecting' | 'open' | 'offline'

/** 자세 분석 프로세스의 라이브 뷰(SSE)에 붙는다. 끊기면 3초 뒤 다시 붙는다.
 *  video가 바뀌면 다시 연결한다 (영상을 받는 연결만 JPEG를 받는다). */
export function useLiveStream(video: boolean) {
  const [status, setStatus] = useState<LiveConnection>('connecting')
  const [hello, setHello] = useState<LiveHello | null>(null)
  const [frame, setFrame] = useState<LiveFrame | null>(null)
  const [calibration, setCalibration] = useState<CalibrationEvent | null>(null)

  useEffect(() => {
    let es: EventSource | null = null
    let timer: ReturnType<typeof setTimeout> | null = null
    let alive = true

    const connect = () => {
      es = new EventSource(`${LIVE_BASE}/stream?video=${video ? 1 : 0}`)
      es.addEventListener('hello', (e) => {
        setHello(JSON.parse((e as MessageEvent).data))
        setStatus('open')
      })
      es.addEventListener('frame', (e) => setFrame(JSON.parse((e as MessageEvent).data)))
      es.addEventListener('calibration', (e) => setCalibration(JSON.parse((e as MessageEvent).data)))
      es.onerror = () => {
        es?.close()
        if (!alive) return
        setStatus('offline')
        timer = setTimeout(connect, RECONNECT_MS)
      }
    }
    connect()
    return () => {
      alive = false
      es?.close()
      if (timer) clearTimeout(timer)
    }
  }, [video])

  return { status, hello, frame, calibration, clearCalibration: () => setCalibration(null) }
}

export async function postLive(path: string, body: object = {}): Promise<{ ok: boolean; status: number; data: Record<string, unknown> }> {
  try {
    const res = await fetch(`${LIVE_BASE}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    const data = await res.json().catch(() => ({}))
    return { ok: res.ok, status: res.status, data }
  } catch {
    return { ok: false, status: 0, data: { detail: '자세 분석에 연결할 수 없습니다' } }
  }
}

/** 자세 분석 로컬 서버에서 JSON을 읽는다. 연결하지 못하면 ok=false, status=0. */
export async function getLive(path: string): Promise<{ ok: boolean; status: number; data: Record<string, unknown> }> {
  try {
    const res = await fetch(`${LIVE_BASE}${path}`, { cache: 'no-store' })
    const data = await res.json().catch(() => ({}))
    return { ok: res.ok, status: res.status, data }
  } catch {
    return { ok: false, status: 0, data: { detail: '자세 분석에 연결할 수 없습니다' } }
  }
}
