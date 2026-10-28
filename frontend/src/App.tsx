import { useEffect, useState } from 'react'
import type { ContextOut } from './types'

const POLL_MS = 2000

// 서버의 상태 값(소문자 영어)을 화면 표기로 바꾼다.
const STATE_LABELS: Record<string, string> = {
  normal: '정상',
  caution: '주의',
  ventilate: '환기 권장',
  low: '낮음',
  ok: '적정',
  high: '높음',
  dark: '어두움',
  bright: '과도함',
  good: 'GOOD',
  warning: 'WARNING',
  bad: 'BAD',
  unknown: '확인 중',
}

const ISSUE_LABELS: Record<string, string> = {
  posture: '자세',
  co2: 'CO2',
  temperature: '온도',
  humidity: '습도',
  light: '조도',
  sitting: '연속 착석',
}

const SEVERITY_LABELS: Record<string, string> = {
  caution: '주의',
  warning: '경고',
  bad: '나쁨',
}

function label(state: string | null | undefined) {
  return state ? `(${STATE_LABELS[state] ?? state})` : ''
}

// 뼈대 단계 화면: 서버에서 받은 값이 이어지는지 확인하는 용도다.
// 실제 대시보드 디자인(docs/figures/fig1, fig2)은 다음 단계에서 만든다.
export default function App() {
  const [context, setContext] = useState<ContextOut | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const res = await fetch('/api/context/current')
        if (!res.ok) throw new Error(`서버 응답 ${res.status}`)
        const body = (await res.json()) as ContextOut
        if (alive) {
          setContext(body)
          setError(null)
        }
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : String(e))
      }
    }
    load()
    const timer = setInterval(load, POLL_MS)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])

  const env = context?.environment
  const posture = context?.posture
  const session = context?.session

  return (
    <main>
      <h1>WorkSense</h1>
      {context?.mode.replay_speed && (
        <p className="replay">기록 재생 중 (×{context.mode.replay_speed}) · 실제 센서 데이터가 아닙니다</p>
      )}
      {error && <p className="error">서버에 연결할 수 없습니다: {error}</p>}

      <section>
        <h2>환경</h2>
        <dl>
          <dt>CO2</dt>
          <dd>{env?.co2_ppm ?? '-'} ppm {label(env?.co2_state)}</dd>
          <dt>온도</dt>
          <dd>{env?.temperature_c ?? '-'} °C {label(env?.temperature_state)}</dd>
          <dt>습도</dt>
          <dd>{env?.humidity_pct ?? '-'} % {label(env?.humidity_state)}</dd>
          <dt>조도</dt>
          <dd>{env?.illuminance_lux ?? '-'} lux {label(env?.light_state)}</dd>
        </dl>
      </section>

      <section>
        <h2>자세</h2>
        <dl>
          <dt>상태</dt>
          <dd>{posture ? STATE_LABELS[posture.state] : '-'}</dd>
          <dt>나쁜 자세 누적</dt>
          <dd>{posture?.bad_minutes ?? 0}분</dd>
          <dt>화면 접근도</dt>
          <dd>{posture?.features?.face_scale_ratio ?? '-'}</dd>
          <dt>고개 숙임 (기준 대비)</dt>
          <dd>{posture?.features?.head_pitch_delta_deg ?? '-'}°</dd>
        </dl>
      </section>

      <section>
        <h2>작업 세션</h2>
        {session?.active ? (
          <dl>
            <dt>상태</dt>
            <dd>{session.on_break ? '휴식 중' : '작업 중'}</dd>
            <dt>작업 시간</dt>
            <dd>{session.work_minutes}분</dd>
            <dt>연속 착석</dt>
            <dd>{session.sitting_minutes}분</dd>
            <dt>휴식</dt>
            <dd>{session.break_count}회</dd>
            <dt>WARNING / BAD 자세</dt>
            <dd>
              {session.warning_posture_minutes}분 / {session.bad_posture_minutes}분
            </dd>
          </dl>
        ) : (
          <p>진행 중인 세션이 없습니다.</p>
        )}
      </section>

      <section>
        <h2>권고</h2>
        {context?.recommendation ? (
          <>
            <p className="recommendation">{context.recommendation.message}</p>
            <p className="reasons">{context.recommendation.reasons.join(' · ')}</p>
          </>
        ) : (
          <p>{context?.mode.paused ? '일시정지 중이라 권고를 보류합니다.' : '지금은 권고가 없습니다.'}</p>
        )}
        {context && context.issues.length > 0 && (
          <ul className="issues">
            {context.issues.map((issue) => (
              <li key={issue.type}>
                {ISSUE_LABELS[issue.type]} · {SEVERITY_LABELS[issue.severity]}
                {issue.trend === 'worsening' ? ' · 악화 중' : ''}
              </li>
            ))}
          </ul>
        )}
      </section>

      <footer>마지막 갱신: {context ? new Date(context.generated_at).toLocaleTimeString() : '-'}</footer>
    </main>
  )
}
