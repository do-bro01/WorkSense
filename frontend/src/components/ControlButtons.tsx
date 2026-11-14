import { useState } from 'react'
import type { ControlReason, ModeView } from '../types'
import { hhmm } from '../format'

type Body = { paused: true; pause_reason: ControlReason } | { paused: false }

// 회의 모드·휴식 (PROJECT_GUIDE.md 7장, 이슈 #24). 켜면 서버가 권고·알림을 보류하고 자세 분석이 카메라를 닫는다.
// 회의 모드는 자리에 있는 것으로 보고 작업 시간을 계속 센다. 휴식은 자리 비움으로 세고, 돌아오면 자동으로 끝난다.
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
    const until = mode.paused_until ? hhmm(mode.paused_until) : ''
    return (
      <span className="ctl">
        <button className="resume" disabled={busy} onClick={() => send({ paused: false })}
          title={until ? `${until}에 자동으로 다시 시작합니다` : undefined}>
          {mode.pause_reason === 'break' ? '휴식 끝' : '다시 시작'}
          {until && ` · ${until}까지`}
        </button>
      </span>
    )
  }
  return (
    <span className="ctl" title={failed ? '서버에 요청하지 못했습니다' : undefined}>
      <button
        disabled={busy}
        onClick={() => send({ paused: true, pause_reason: 'meeting' })}
        title="회의 중에는 카메라와 알림을 멈춥니다. 자리에 있는 것으로 보고 작업 시간은 계속 셉니다."
      >
        회의 모드
      </button>
      <button
        disabled={busy}
        onClick={() => send({ paused: true, pause_reason: 'break' })}
        title="쉬는 동안 알림을 멈추고 휴식으로 셉니다. 자리를 떠났다가 돌아오면 자동으로 다시 시작합니다."
      >
        휴식
      </button>
    </span>
  )
}
