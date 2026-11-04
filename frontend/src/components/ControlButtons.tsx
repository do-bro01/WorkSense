import { useState } from 'react'
import type { ControlReason, ModeView } from '../types'

type Body = { paused: true; pause_reason: ControlReason } | { paused: false }

/** "14:30" (자동으로 풀리는 시각) */
function untilText(iso: string | null): string {
  return iso ? new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false }) : ''
}

// 회의 모드·일시정지 (PROJECT_GUIDE.md 7장). 켜면 서버가 권고·알림을 보류하고 자세 분석이 카메라를 닫는다.
export function ControlButtons({ mode, onChange }: { mode: ModeView; onChange: () => void }) {
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState(false)

  const send = async (body: Body) => {
    setBusy(true)
    try {
      const res = await fetch('/api/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      setFailed(!res.ok)
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
      onChange()
    }
  }

  if (mode.controlled) {
    const until = untilText(mode.paused_until)
    return (
      <span className="ctl">
        <button className="resume" disabled={busy} onClick={() => send({ paused: false })}
          title={until ? `${until}에 자동으로 다시 시작합니다` : undefined}>
          다시 시작{until && ` · ${until}까지`}
        </button>
      </span>
    )
  }
  return (
    <span className="ctl" title={failed ? '서버에 요청하지 못했습니다' : '켜면 자세 분석과 알림을 멈추고, 정해진 시간 뒤 자동으로 다시 시작합니다'}>
      <button disabled={busy} onClick={() => send({ paused: true, pause_reason: 'meeting' })}>회의 모드</button>
      <button disabled={busy} onClick={() => send({ paused: true, pause_reason: 'user' })}>일시정지</button>
    </span>
  )
}
