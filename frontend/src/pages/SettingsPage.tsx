import { useEffect, useState } from 'react'
import { hhmm } from '../format'

interface Settings {
  posture_warning_after_sec: 30 | 60 | 120
  looking_down_caution_min: 10 | 20 | 30
  camera_mode: 'continuous' | 'interval' | null
  camera_interval_sec: 5 | 10 | 30
  updated_at?: string | null
}

type Option<T> = { value: T; label: string }

function Seg<T extends string | number | null>({
  name,
  value,
  options,
  onPick,
  disabled,
}: {
  name: string
  value: T
  options: Option<T>[]
  onPick: (v: T) => void
  disabled: boolean
}) {
  return (
    <div className="seg" role="radiogroup" aria-label={name}>
      {options.map((o) => (
        <button
          key={String(o.value)}
          role="radio"
          aria-checked={o.value === value}
          className={o.value === value ? 'on' : ''}
          disabled={disabled}
          onClick={() => onPick(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/** 설정 화면 (설계 2026-11-13 6.9). 누르는 즉시 저장하고, 판정 기준은 서버에서 바로 바뀐다. */
export function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)

  useEffect(() => {
    fetch('/api/settings')
      .then((r) => r.json())
      .then(setS)
      .catch(() => setNote('서버에 연결할 수 없어요'))
  }, [])

  const save = async (patch: Partial<Settings>) => {
    if (!s) return
    const next = { ...s, ...patch }
    setBusy(true)
    try {
      const { updated_at: _, ...body } = next
      void _
      const res = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      if (!res.ok) throw new Error(String(res.status))
      setS(await res.json())
      setNote('저장했어요')
    } catch {
      setNote('저장하지 못했어요')
    } finally {
      setBusy(false)
    }
  }

  if (!s) return <section className="card rise">{note ?? '불러오는 중…'}</section>

  return (
    <section className="card settings rise">
      <div className="card-head">
        <h2>설정</h2>
        {note && (
          <span className="settings-note" role="status">
            {note}
            {s.updated_at && note === '저장했어요' ? ` · ${hhmm(s.updated_at)}` : ''}
          </span>
        )}
      </div>

      <div className="setting">
        <div>
          <p className="setting-name">나쁜 자세 경고까지</p>
          <p className="setting-help">나쁜 자세가 이만큼 이어지면 WARNING이 돼요. 짧으면 빨리 알고, 길면 알림이 줄어요.</p>
        </div>
        <Seg
          name="나쁜 자세 경고까지"
          value={s.posture_warning_after_sec}
          disabled={busy}
          onPick={(v) => save({ posture_warning_after_sec: v })}
          options={[
            { value: 30, label: '30초' },
            { value: 60, label: '1분' },
            { value: 120, label: '2분' },
          ]}
        />
      </div>

      <div className="setting">
        <div>
          <p className="setting-name">아래 보기 허용 시간</p>
          <p className="setting-help">필기·읽기처럼 아래를 보는 건 바로 경고하지 않아요. 이만큼 이어지면 고개를 들라고 권해요.</p>
        </div>
        <Seg
          name="아래 보기 허용 시간"
          value={s.looking_down_caution_min}
          disabled={busy}
          onPick={(v) => save({ looking_down_caution_min: v })}
          options={[
            { value: 10, label: '10분' },
            { value: 20, label: '20분' },
            { value: 30, label: '30분' },
          ]}
        />
      </div>

      <div className="setting">
        <div>
          <p className="setting-name">카메라</p>
          <p className="setting-help">
            가끔 켜기는 잠깐 켜서 확인하고 바로 꺼요. 줌·팀즈와 카메라를 같이 써야 할 때 고르세요. 자동은 맥 계속 켜기, 윈도우 가끔 켜기예요.
          </p>
        </div>
        <Seg
          name="카메라 모드"
          value={s.camera_mode}
          disabled={busy}
          onPick={(v) => save({ camera_mode: v })}
          options={[
            { value: null, label: '자동' },
            { value: 'continuous', label: '계속 켜기' },
            { value: 'interval', label: '가끔 켜기' },
          ]}
        />
      </div>
      {s.camera_mode === 'interval' && (
        <div className="setting">
          <div>
            <p className="setting-name">가끔 켜기 간격</p>
          </div>
          <Seg
            name="가끔 켜기 간격"
            value={s.camera_interval_sec}
            disabled={busy}
            onPick={(v) => save({ camera_interval_sec: v })}
            options={[
              { value: 5, label: '5초' },
              { value: 10, label: '10초' },
              { value: 30, label: '30초' },
            ]}
          />
        </div>
      )}
      <p className="live-foot">알림 방식(묶어서 / 따로)은 대시보드의 최근 권고 칸에서 바꿀 수 있어요.</p>
    </section>
  )
}
