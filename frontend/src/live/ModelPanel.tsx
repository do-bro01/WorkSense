import type { ContextOut } from '../types'
import { label, toneOf } from '../format'
import { BAD_CLASSES, CLASS_LABELS, POSTURE_CLASSES, type LiveFrame } from './types'
import { topClass } from './judge'

const MODEL_LABELS: Record<string, string> = {
  face_shoulder: '얼굴+어깨 모델',
  face: '얼굴 모델 (어깨가 안 보임)',
}

/** 모델 이름 칸. 모델 정보는 분석 프레임에만 실려 오므로, 프레임이 없거나 얼굴을 못 찾았을 때를 "모델 없음"과 구별한다. */
export function modelHeadline(frame: LiveFrame | null): string {
  if (!frame) return '자세 분석 꺼짐'
  if (frame.status !== 'ok') return '판정 대기'
  return frame.model ? MODEL_LABELS[frame.model.name] : '모델 없음 · 규칙으로 판정'
}

/** 30 → "30초", 60 → "1분", 90 → "1분 30초" */
function secText(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.round(sec % 60)
  return m === 0 ? `${s}초` : s === 0 ? `${m}분` : `${m}분 ${s}초`
}

function elapsed(since: string | null, now: string): string {
  if (!since) return ''
  const s = Math.max(0, Math.round((new Date(now).getTime() - new Date(since).getTime()) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}째`
}

/** 오른쪽 패널: 직접 학습한 모델이 자세 4가지에 매긴 확률, 지금 쓰는 모델, 서버가 정한 자세 상태. */
export function ModelPanel({ frame, context }: { frame: LiveFrame | null; context: ContextOut | null }) {
  const model = frame?.status === 'ok' ? frame.model : null
  const top = model ? topClass(model.probs) : null
  const f = frame?.status === 'ok' ? frame.features : null
  const posture = context?.posture

  return (
    <aside className="model-panel" aria-label="모델 판정">
      <p className="panel-kicker">자세 판정</p>
      <p className="model-name">{modelHeadline(frame)}</p>
      <ul className="probs">
        {POSTURE_CLASSES.map((c) => {
          const p = model?.probs[c] ?? 0
          const tone = c === top ? (BAD_CLASSES.includes(c) ? 'bad' : c === 'looking_down' ? 'warn' : 'good') : 'muted'
          return (
            <li key={c} className={`prob-bar ${tone}${c === top ? ' top' : ''}`}>
              <span className="prob-label">{CLASS_LABELS[c]}</span>
              <span className="prob-value">{model ? `${Math.round(p * 100)}%` : '-'}</span>
              <span className="prob-track" aria-hidden="true">
                <span className="prob-fill" style={{ transform: `scaleX(${p})` }} />
              </span>
            </li>
          )
        })}
      </ul>
      {!model && f && (
        <p className="rule-note">
          이마 높이 {f.head_top_ratio.toFixed(2)} (기준 1.15) · 고개 {f.head_pitch_delta_deg.toFixed(0)}° (기준 20°)
        </p>
      )}
      {posture && context && (
        <div className="server-state">
          <span className="k">서버 판정</span>
          <span className={`chip ${toneOf(posture.state)}`}>{label(posture.state)}</span>
          <span className="since">{posture.state !== 'unknown' ? elapsed(posture.since, context.generated_at) : ''}</span>
        </div>
      )}
      <p className="panel-foot">나쁜 자세가 {secText(posture?.warning_after_sec ?? 30)} 이어지면 WARNING, {secText(posture?.bad_after_sec ?? 60)}이면 BAD가 됩니다. 잠깐 숙인 것은 세지 않습니다.</p>
    </aside>
  )
}
