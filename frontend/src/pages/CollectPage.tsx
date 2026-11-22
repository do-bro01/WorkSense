import { useCallback, useEffect, useRef, useState } from 'react'
import { getLive, postLive, useLiveStream } from '../useLiveStream'
import { LiveCanvas } from '../live/LiveCanvas'
import type { LiveFrame } from '../live/types'
import { beep, unlockAudio } from '../collect/beep'
import {
  COUNTDOWN_SEC,
  FAST_COUNTDOWN_SEC,
  FAST_SEGMENT_SEC,
  FRAMING_GUIDE,
  MODE_FRAMING,
  PARTICIPANT_RE,
  POSE_GUIDE,
  SEGMENT_SEC,
  angleTip,
  heightGuide,
  nextStep,
  stepKey,
  stepsFor,
  type Framing,
  type Mode,
  type Step,
} from '../collect/steps'

type Phase = 'ready' | 'countdown' | 'recording' | 'saving'
const SKIPPED = -1

// 진행 상황은 저장된 파일이 기준이다 (GET /record/progress). 브라우저에는 "건너뜀"만 남긴다.
// v2: 2026-11-16 구도를 하나로 줄이면서 예전 기록(ws.collect.<번호>)은 쓰지 않는다.
function skipKey(pid: string) {
  return `ws.collect.v2.${pid}.skipped`
}

function loadSkipped(pid: string): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(skipKey(pid)) ?? '[]')
    return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : []
  } catch {
    return []
  }
}

function saveSkipped(pid: string, done: Record<string, number>) {
  try {
    const keys = Object.entries(done)
      .filter(([, n]) => n === SKIPPED)
      .map(([k]) => k)
    localStorage.setItem(skipKey(pid), JSON.stringify(keys))
  } catch {
    // 저장할 수 없어도 이번 진행은 화면에 남는다
  }
}

/** 저장된 구간(서버)과 건너뛴 구간(브라우저)을 합친다. 저장된 파일이 있으면 그쪽이 이긴다. */
async function loadProgress(pid: string): Promise<{ done: Record<string, number>; error: string | null }> {
  const done: Record<string, number> = {}
  for (const k of loadSkipped(pid)) done[k] = SKIPPED
  const res = await getLive(`/record/progress?participant=${encodeURIComponent(pid)}`)
  if (!res.ok) return { done, error: `저장된 진행 상황을 불러오지 못했습니다: ${String(res.data.detail ?? res.status)}` }
  const segments = (res.data.segments ?? {}) as Record<string, number>
  for (const [k, n] of Object.entries(segments)) if (typeof n === 'number' && n > 0) done[k] = n
  return { done, error: null }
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
function Intro({ onStart, busy }: { onStart: (pid: string, mode: Mode) => void; busy: boolean }) {
  const [pid, setPid] = useState('')
  const [agree, setAgree] = useState(false)
  const [saved, setSaved] = useState(0) // 이 번호로 이미 저장된 구간 수
  const valid = PARTICIPANT_RE.test(pid)
  // 이미 쓴 번호를 새 참가자에게 주면 다시 찍기로 예전 기록이 바뀔 수 있어서 미리 알린다 (2026-11-22, P1~P19 사용 중)
  useEffect(() => {
    setSaved(0)
    if (!valid) return
    let alive = true
    const timer = window.setTimeout(async () => {
      const res = await getLive(`/record/progress?participant=${encodeURIComponent(pid)}`)
      if (!alive || !res.ok) return
      const segments = (res.data.segments ?? {}) as Record<string, number>
      setSaved(Object.values(segments).filter((n) => typeof n === 'number' && n > 0).length)
    }, 300)
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [pid, valid])
  return (
    <section className="card collect-intro rise">
      <h2>데이터 수집</h2>
      <p className="collect-lead">자세 모델을 학습시키기 위한 데이터를 모읍니다. 한 사람에 8분쯤 걸립니다.</p>
      <ul className="collect-points">
        <li>어깨가 보이는 구도에서 화면 안내를 따라 기준 자세와 자세 4가지를 취합니다. 자세마다 "시작"을 누르면 3초 뒤 기록합니다.</li>
        <li>기록 시작과 끝은 소리로 알려 드립니다. 소리를 켜 주세요.</li>
        <li>노트와 펜을 준비해 주세요. 마지막 자세는 필기입니다.</li>
        <li>잘못 찍은 구간은 왼쪽 목록에서 눌러 다시 찍을 수 있습니다.</li>
        <li>영상과 사진은 저장하지 않습니다. 얼굴·어깨 점의 좌표와 자세 이름만 이 노트북에 저장합니다.</li>
      </ul>
      <label className="field">
        <span>참가자 번호</span>
        <input value={pid} onChange={(e) => setPid(e.target.value.trim())} placeholder="예: P20" maxLength={4} aria-invalid={pid !== '' && !valid} />
        {pid !== '' && !valid && <small>P1~P999 형식으로 적어 주세요.</small>}
        {valid && saved > 0 && (
          <small className="collect-warn" role="status">
            {pid}는 이미 {saved}개 구간이 저장된 번호입니다. 같은 사람이 이어서 찍을 때만 쓰고, 새 참가자는 다른 번호를 쓰세요.
          </small>
        )}
      </label>
      <label className="check">
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        <span>영상은 저장하지 않고 점 좌표만 저장하는 것에 동의합니다</span>
      </label>
      <button className="primary-btn" disabled={!valid || !agree || busy} onClick={() => onStart(pid, 'train')}>
        {busy ? '불러오는 중…' : '수집 시작'}
      </button>
      {/* 확인용 촬영은 참가자가 실수로 고르지 않게 접어 둔다 (2026-11-16: 동의 칸 옆 체크 칸을 함께 눌러 머리만 구도로 시작된 일) */}
      <details className="collect-extra">
        <summary>진행자용: 확인용 촬영</summary>
        <p>
          머리만 나오는 구도로 5구간을 찍습니다. 학습에는 쓰지 않고, 얼굴 모델이 머리만 나오는 화면에서도 맞는지 시험하는 데만 씁니다. 참가자
          촬영에서는 쓰지 않습니다.
        </p>
        <button className="text-btn" disabled={!valid || !agree || busy} onClick={() => onStart(pid, 'check')}>
          확인용으로 시작
        </button>
      </details>
    </section>
  )
}

function Summary({ done, steps }: { done: Record<string, number>; steps: Step[] }) {
  return (
    <table className="collect-summary">
      <thead>
        <tr>
          <th>자세</th>
          <th>프레임</th>
        </tr>
      </thead>
      <tbody>
        {steps.map((s) => {
          const n = done[stepKey(s)]
          return (
            <tr key={stepKey(s)}>
              <td>{POSE_GUIDE[s.pose].title}</td>
              <td>{n == null ? '-' : n === SKIPPED ? '건너뜀' : `${n}개`}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

/** 진행 목록. 찍었거나 건너뛴 구간은 눌러서 다시 찍을 수 있다 (2026-11-16). */
function StepList({
  done,
  steps,
  current,
  onPick,
}: {
  done: Record<string, number>
  steps: Step[]
  current: Step | null
  onPick: ((s: Step) => void) | null
}) {
  return (
    <div className="collect-steps" aria-label="진행 순서">
      <span className="collect-framing">{FRAMING_GUIDE[steps[0].framing].title}</span>
      <ol>
        {steps.map((s) => {
          const key = stepKey(s)
          const isCurrent = current !== null && stepKey(current) === key
          const state = isCurrent ? 'current' : key in done ? (done[key] === SKIPPED ? 'skipped' : 'done') : 'todo'
          const mark = state === 'current' ? '▶ ' : state === 'done' ? '✓ ' : state === 'skipped' ? '– ' : '· '
          const label = `${mark}${POSE_GUIDE[s.pose].title}`
          return (
            <li key={key} className={state} aria-current={isCurrent ? 'step' : undefined}>
              {onPick && (state === 'done' || state === 'skipped') ? (
                <button className="step-pick" onClick={() => onPick(s)} title="눌러서 다시 찍기">
                  {label}
                  <span className="step-redo">다시 찍기</span>
                </button>
              ) : (
                label
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

export function CollectPage() {
  const [pid, setPid] = useState<string | null>(null)
  const [mode, setMode] = useState<Mode>('train')
  const [loading, setLoading] = useState(false)
  const [done, setDone] = useState<Record<string, number>>({})
  const [picked, setPicked] = useState<Step | null>(null)
  const [ackFraming, setAckFraming] = useState<Framing | null>(null)
  const [phase, setPhase] = useState<Phase>('ready')
  const [left, setLeft] = useState(0)
  const [message, setMessage] = useState<string | null>(null)
  const { status, hello, frame } = useLiveStream(false)
  const fast = isFast()
  const t0 = useRef(0)
  const phaseRef = useRef<Phase>('ready')
  const steps = stepsFor(mode)
  const step = picked ?? nextStep(done, steps)
  const redo = picked !== null && stepKey(picked) in done

  const setP = (p: Phase) => {
    phaseRef.current = p
    setPhase(p)
  }

  const markDone = useCallback(
    (key: string, n: number) => {
      setDone((prev) => {
        const next = { ...prev, [key]: n }
        if (pid) saveSkipped(pid, next)
        return next
      })
      setPicked(null)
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

  const pick = (s: Step) => {
    setPicked(s)
    setMessage(null)
  }

  if (!pid)
    return (
      <Intro
        busy={loading}
        onStart={async (p, m) => {
          setLoading(true)
          const { done: loaded, error } = await loadProgress(p)
          setLoading(false)
          setDone(loaded)
          setMode(m)
          setPid(p)
          setMessage(error)
        }}
      />
    )

  const shoulders = shouldersVisible(frame)
  let warning: string | null = null
  if (step && status === 'open' && frame?.status === 'ok') {
    if (step.framing === 'shoulders' && shoulders === false) warning = '어깨가 잘 안 보입니다. 화면을 조금 앞으로 기울이거나 뒤로 앉아 주세요.'
    if (step.framing === 'head_only' && shoulders === true) warning = '어깨가 보입니다. 화면을 뒤로 젖히거나 가까이 앉아 머리만 나오게 해 주세요.'
  }
  const showFraming = step && !redo && step.pose === 'baseline' && ackFraming !== step.framing && phase === 'ready'

  return (
    <section className="card collect rise">
      <div className="card-head">
        <h2>데이터 수집 · 참가자 {pid}</h2>
        {mode === 'check' && <span className="chip warn">확인용 · 머리만 · 학습에 안 씀</span>}
        {status !== 'open' && <span className="chip bad">자세 분석 연결 안 됨</span>}
      </div>
      <div className="collect-body">
        <StepList done={done} steps={steps} current={step} onPick={phase === 'ready' ? pick : null} />
        <div className="live-stage">
          <LiveCanvas hello={hello} frame={frame} showVideo={false} />
        </div>
        <div className="collect-guide">
          {!step ? (
            <>
              <h3>수집을 마쳤습니다</h3>
              {message && <p className="collect-msg">{message}</p>}
              <p>참여해 주셔서 감사합니다. 구간별로 저장된 프레임 수입니다.</p>
              <Summary done={done} steps={steps} />
              <p className="collect-note">잘못 찍은 구간이 있으면 왼쪽 목록에서 눌러 다시 찍을 수 있습니다.</p>
            </>
          ) : showFraming ? (
            <>
              <p className="panel-kicker">다음 구도</p>
              <h3>{FRAMING_GUIDE[step.framing].title}</h3>
              <p>{FRAMING_GUIDE[step.framing].body}</p>
              {MODE_FRAMING.train === step.framing && <p className="collect-height">{heightGuide(pid)}</p>}
              {warning && <p className="collect-warn">{warning}</p>}
              {message && <p className="collect-msg">{message}</p>}
              <button className="primary-btn" onClick={() => setAckFraming(step.framing)}>
                이 구도로 시작
              </button>
            </>
          ) : (
            <>
              <p className="panel-kicker">{redo ? '다시 찍기' : '지금 할 자세'}</p>
              <h3>{POSE_GUIDE[step.pose].title}</h3>
              <p>{POSE_GUIDE[step.pose].body}</p>
              {redo && phase === 'ready' && (
                <p className="collect-note">
                  이미 찍은 구간입니다. 새로 저장되면 이전 기록을 바꾸고, 저장되지 않으면 이전 기록이 남습니다.
                </p>
              )}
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
                    {picked ? (
                      <button className="text-btn" onClick={() => setPicked(null)}>
                        취소
                      </button>
                    ) : (
                      <button className="text-btn" onClick={skip}>
                        건너뛰기
                      </button>
                    )}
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
