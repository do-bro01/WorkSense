import { useState } from 'react'
import type { InterventionRecord, NotifyMode } from '../types'
import { usePoll } from '../usePoll'
import { hhmm } from '../format'

const OUTCOME: Record<InterventionRecord['outcome'], { text: string; tone: string }> = {
  pending: { text: '판단 중', tone: 'muted' },
  followed: { text: '따름', tone: 'good' },
  ignored: { text: '무시', tone: 'warn' },
}

async function post(url: string, body: unknown): Promise<boolean> {
  try {
    const res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    return res.ok
  } catch {
    return false
  }
}

// 최근 권고와 반응. 평가(PROJECT_GUIDE.md 11장)를 위해 알림 방식을 바꾸고, 부적절했던 알림을 표시한다.
// 데스크톱 알림에는 버튼을 달지 않으므로 표시는 여기서 한다.
export function RecentInterventions({ mode, onModeChange }: { mode: NotifyMode; onModeChange: () => void }) {
  const { data, refresh } = usePoll<InterventionRecord[]>('/api/interventions?limit=8', 10000)
  const [busy, setBusy] = useState(false)

  const setMode = async (next: NotifyMode) => {
    setBusy(true)
    await post('/api/settings/notify-mode', { mode: next })
    setBusy(false)
    onModeChange()
  }
  const toggle = async (rec: InterventionRecord) => {
    await post(`/api/interventions/${rec.id}/feedback`, { inappropriate: !rec.inappropriate })
    refresh()
  }

  return (
    <section className="card wide rise" style={{ '--i': 6 } as React.CSSProperties}>
      <div className="card-head">
        <h2>최근 권고</h2>
        <span className="seg" title="평가용: 하루씩 번갈아 쓰며 알림 수를 비교합니다">
          <span>알림 방식</span>
          <button className={mode === 'combined' ? 'on' : ''} disabled={busy || mode === 'combined'} onClick={() => setMode('combined')}>
            묶어서
          </button>
          <button className={mode === 'separate' ? 'on' : ''} disabled={busy || mode === 'separate'} onClick={() => setMode('separate')}>
            따로
          </button>
        </span>
      </div>
      {data && data.length === 0 && <p className="empty-note">아직 권고가 없습니다.</p>}
      <ul className="log">
        {(data ?? []).map((rec) => (
          <li key={rec.id}>
            <span className="t">{hhmm(rec.issued_at)}</span>
            <span className="msg">
              {rec.message}
              {rec.reasons.length > 0 && <span className="why">{rec.reasons.join(' · ')}</span>}
            </span>
            <span className={`chip ${OUTCOME[rec.outcome].tone}`}>{OUTCOME[rec.outcome].text}</span>
            <button className={rec.inappropriate ? 'flag on' : 'flag'} onClick={() => toggle(rec)}
              title="상황에 맞지 않는 알림이었다면 표시해 주세요 (평가: 잘못된 알림 비율)">
              {rec.inappropriate ? '부적절 ✓' : '부적절'}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
