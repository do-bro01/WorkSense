import { useCallback, useEffect, useRef, useState } from 'react'
import { postLive, useLiveStream } from '../useLiveStream'
import { LiveCanvas } from '../live/LiveCanvas'
import type { LiveFrame } from '../live/types'
import { beep, unlockAudio } from '../collect/beep'
import {
  ALL_STEPS,
  COUNTDOWN_SEC,
  FAST_COUNTDOWN_SEC,
  FAST_SEGMENT_SEC,
  FRAMING_GUIDE,
  FRAMINGS_IN_ORDER,
  PARTICIPANT_RE,
  POSE_GUIDE,
  SEGMENT_SEC,
  angleTip,
  nextStep,
  stepKey,
  type Framing,
  type Step,
} from '../collect/steps'

type Phase = 'ready' | 'countdown' | 'recording' | 'saving'
const SKIPPED = -1

function storageKey(pid: string) {
  return `ws.collect.${pid}`
}

function loadDone(pid: string): Record<string, number> {
  try {
    return JSON.parse(localStorage.getItem(storageKey(pid)) ?? '{}')
  } catch {
    return {}
  }
}

function saveDone(pid: string, done: Record<string, number>) {
  try {
    localStorage.setItem(storageKey(pid), JSON.stringify(done))
  } catch {
    // 저장할 수 없어도 이번 진행은 화면에 남는다
  }
}

function isFast(): boolean {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get('fast') === '1'
}

function shouldersVisible(frame: LiveFrame | null): boolean | null {
  const pose = frame?.pose
  if (!pose) return frame?.face ? false : null
  return [11, 12].every((i) => (pose[i]?.[3] ?? 0) >= 0.5)
}

/** 시작 화면: 참가자 번호와 동의 */
function Intro({ onStart }: { onStart: (pid: string) => void }) {
  const [pid, setPid] = useState('')
  const [agree, setAgree] = useState(false)
  const valid = PARTICIPANT_RE.test(pid)
  return (
    <section className="card collect-intro rise">
      <h2>데이터 수집</h2>
      <p className="collect-lead">자세 모델을 학습시키기 위한 데이터를 모읍니다. 한 사람에 20분쯤 걸립니다.</p>
      <ul className="collect-points">
        <li>화면 안내를 따라 자세 6가지를 두 가지 구도로 취합니다. 자세마다 "시작"을 누르면 3초 뒤 기록합니다.</li>
        <li>기록 시작과 끝은 소리로 알려 드립니다. 소리를 켜 주세요.</li>
        <li>노트와 펜을 준비해 주세요. 마지막 자세는 필기입니다.</li>
        <li>영상과 사진은 저장하지 않습니다. 얼굴·어깨 점의 좌표와 자세 이름만 이 노트북에 저장합니다.</li>
      </ul>
      <label className="field">
        <span>참가자 번호</span>
        <input value={pid} onChange={(e) => setPid(e.target.value.trim())} placeholder="P1" maxLength={4} aria-invalid={pid !== '' && !valid} />
        {pid !== '' && !valid && <small>P1~P999 형식으로 적어 주세요.</small>}
      </label>
      <label className="check">
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        <span>영상은 저장하지 않고 점 좌표만 저장하는 것에 동의합니다</span>
      </label>
      <button className="primary-btn" disabled={!valid || !agree} onClick={() => onStart(pid)}>
        수집 시작
      </button>
    </section>
  )
}

function Summary({ done }: { done: Record<string, number> }) {
  return (
    <table className="collect-summary">
      <thead>
        <tr>
          <th>구도</th>
          <th>자세</th>
          <th>프레임</th>
        </tr>
      </thead>
      <tbody>
        {ALL_STEPS.map((s) => {
          const n = done[stepKey(s)]
          return (
            <tr key={stepKey(s)}>
              <td>{s.framing === 'shoulders' ? '어깨 보이게' : '머리만'}</td>
              <td>{POSE_GUIDE[s.pose].title}</td>
              <td>{n == null ? '-' : n === SKIPPED ? '건너뜀' : `${n}개`}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function StepList({ done, current }: { done: Record<string, number>; current: Step | null }) {
  return (
    <ol className="collect-steps" aria-label="진행 순서">
      {FRAMINGS_IN_ORDER.map((framing) => (
        <li key={framing}>
          <span className="collect-framing">{FRAMING_GUIDE[framing].title}</span>
          <ol>
            {ALL_STEPS.filter((s) => s.framing === framing).map((s) => {
              const key = stepKey(s)
              const state = key in done ? 'done' : current && stepKey(current) === key ? 'current' : 'todo'
              return (
                <li key={key} className={state} aria-current={state === 'current' ? 'step' : undefined}>
                  {state === 'done' ? '✓ ' : state === 'current' ? '▶ ' : '· '}
                  {POSE_GUIDE[s.pose].title}
                </li>
              )
            })}
          </ol>
        </li>
      ))}
    </ol>
  )
}

export function CollectPage() {
  const [pid, setPid] = useState<string | null>(null)
  const [done, setDone] = useState<Record<string, number>>({})
  const [ackFraming, setAckFraming] = useState<Framing | null>(null)
  const [phase, setPhase] = useState<Phase>('ready')
  const [left, setLeft] = useState(0)
  const [message, setMessage] = useState<string | null>(null)
  const { status, hello, frame } = useLiveStream(false)
  const fast = isFast()
  const t0 = useRef(0)
  const phaseRef = useRef<Phase>('ready')
  const step = nextStep(done)

  const setP = (p: Phase) => {
    phaseRef.current = p
    setPhase(p)
  }

  const markDone = useCallback(
    (key: string, n: number) => {
      setDone((prev) => {
        const next = { ...prev, [key]: n }
        if (pid) saveDone(pid, next)
        return next
      })
    },
    [pid],
  )

  // 다른 화면으로 나가면 기록 중인 구간을 버린다
  useEffect(
    () => () => {
      if (phaseRef.current === 'recording') void postLive('/record/stop', { discard: true })
    },
    [],
  )

  // 카운트다운 → 기록 → 저장
  useEffect(() => {
    if (!step || (phase !== 'countdown' && phase !== 'recording')) return
    const countdown = fast ? FAST_COUNTDOWN_SEC : COUNTDOWN_SEC
    const seconds = fast ? FAST_SEGMENT_SEC : SEGMENT_SEC[step.pose]
    const timer = setInterval(async () => {
      const el = (performance.now() - t0.current) / 1000
      if (phaseRef.current === 'countdown') {
        setLeft(Math.max(0, countdown - el))
        if (el < countdown) return
        setP('saving') // 요청이 끝날 때까지 다시 들어오지 않게
        const body = { participant: pid, framing: step.framing, pose: step.pose }
        let res = await postLive('/record/start', body)
        if (res.status === 409) {
          // 이전에 끝나지 않은 구간이 남아 있다 (다른 탭 등). 버리고 다시 시작한다
          await postLive('/record/stop', { discard: true })
          res = await postLive('/record/start', body)
        }
        if (!res.ok) {
          setMessage(`기록을 시작하지 못했습니다: ${String(res.data.detail ?? res.status)}`)
          setP('ready')
          return
        }
        beep('start')
        t0.current = performance.now()
        setP('recording')
      } else if (phaseRef.current === 'recording') {
        setLeft(Math.max(0, seconds - el))
        if (el < seconds) return
        setP('saving')
        const res = await postLive('/record/stop')
        beep('end')
        const frames = Number(res.data.frames ?? 0)
        if (res.ok && frames > 0) {
          markDone(stepKey(step), frames)
          setMessage(`${POSE_GUIDE[step.pose].title}: 저장했습니다 · 프레임 ${frames}개`)
        } else if (res.status === 409) {
          setMessage('연결이 끊겨 이 구간을 버렸습니다. 다시 찍어 주세요.')
        } else {
          setMessage('얼굴을 찾지 못해 저장하지 않았습니다. 화면 정면에 앉아 다시 찍어 주세요.')
        }
        setP('ready')
      }
    }, 100)
    return () => clearInterval(timer)
  }, [phase, step, fast, pid, markDone])

  const start = () => {
    unlockAudio()
    setMessage(null)
    t0.current = performance.now()
    setLeft(fast ? FAST_COUNTDOWN_SEC : COUNTDOWN_SEC)
    setP('countdown')
  }

  const retry = async () => {
    if (phaseRef.current === 'recording') await postLive('/record/stop', { discard: true })
    setP('ready')
    setMessage('방금 구간을 버렸습니다. 준비되면 다시 시작해 주세요.')
  }

  const skip = () => {
    if (!step) return
    markDone(stepKey(step), SKIPPED)
    setMessage(`${POSE_GUIDE[step.pose].title}: 건너뛰었습니다`)
  }

  if (!pid)
    return (
      <Intro
        onStart={(p) => {
          setPid(p)
          setDone(loadDone(p))
        }}
      />
    )

  const shoulders = shouldersVisible(frame)
  let warning: string | null = null
  if (step && status === 'open' && frame?.status === 'ok') {
    if (step.framing === 'shoulders' && shoulders === false) warning = '어깨가 잘 안 보입니다. 화면을 조금 앞으로 기울이거나 뒤로 앉아 주세요.'
    if (step.framing === 'head_only' && shoulders === true) warning = '어깨가 보입니다. 화면을 뒤로 젖히거나 가까이 앉아 머리만 나오게 해 주세요.'
  }
  const showFraming = step && step.pose === 'baseline' && ackFraming !== step.framing && phase === 'ready'

  return (
    <section className="card collect rise">
      <div className="card-head">
        <h2>데이터 수집 · 참가자 {pid}</h2>
        {status !== 'open' && <span className="chip bad">자세 분석 연결 안 됨</span>}
      </div>
      <div className="collect-body">
        <StepList done={done} current={step} />
        <div className="live-stage">
          <LiveCanvas hello={hello} frame={frame} showVideo={false} />
        </div>
        <div className="collect-guide">
          {!step ? (
            <>
              <h3>수집을 마쳤습니다</h3>
              {message && <p className="collect-msg">{message}</p>}
              <p>참여해 주셔서 감사합니다. 구간별로 저장된 프레임 수입니다.</p>
              <Summary done={done} />
            </>
          ) : showFraming ? (
            <>
              <p className="panel-kicker">다음 구도</p>
              <h3>{FRAMING_GUIDE[step.framing].title}</h3>
              <p>{FRAMING_GUIDE[step.framing].body}</p>
              {warning && <p className="collect-warn">{warning}</p>}
              {message && <p className="collect-msg">{message}</p>}
              <button className="primary-btn" onClick={() => setAckFraming(step.framing)}>
                이 구도로 시작
              </button>
            </>
          ) : (
            <>
              <p className="panel-kicker">지금 할 자세</p>
              <h3>{POSE_GUIDE[step.pose].title}</h3>
              <p>{POSE_GUIDE[step.pose].body}</p>
              {warning && <p className="collect-warn">{warning}</p>}
              {phase === 'countdown' && <p className="collect-count">준비 {Math.ceil(left)}</p>}
              {phase === 'recording' && (
                <div className="collect-rec">
                  <p>기록 중 · {Math.ceil(left)}초 남음</p>
                  {(() => {
                    const total = fast ? FAST_SEGMENT_SEC : SEGMENT_SEC[step.pose]
                    const tip = angleTip(step.pose, 1 - left / total)
                    return tip && <p className="collect-tip" role="status">{tip}</p>
                  })()}
                  <span className="cal-track">
                    <span
                      className="cal-fill"
                      style={{ transform: `scaleX(${1 - left / (fast ? FAST_SEGMENT_SEC : SEGMENT_SEC[step.pose])})` }}
                    />
                  </span>
                </div>
              )}
              {message && <p className="collect-msg">{message}</p>}
              <div className="collect-actions">
                {phase === 'ready' && (
                  <>
                    <button className="primary-btn" onClick={start} disabled={status !== 'open'}>
                      시작
                    </button>
                    <button className="text-btn" onClick={skip}>
                      건너뛰기
                    </button>
                  </>
                )}
                {(phase === 'countdown' || phase === 'recording') && (
                  <button className="text-btn" onClick={retry}>
                    다시 찍기
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
