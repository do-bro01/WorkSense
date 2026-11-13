import { BAD_CLASSES, type LiveFrame, type PostureClass } from './types'

// 판정 기준 (backend/config/posture.yaml 규칙). 모델이 없을 때 색을 정하는 데 쓴다
const HEAD_TOP_LIMIT = 1.15
const PITCH_LIMIT = 20

export type Tone = 'good' | 'warn' | 'bad' | 'muted'

/** 이 프레임이 어떤 자세로 보이는지. 모델이 있으면 가장 높은 확률, 없으면 규칙. */
export function frameTone(frame: LiveFrame | null): Tone {
  if (!frame || frame.status !== 'ok') return 'muted'
  if (frame.model) {
    const top = topClass(frame.model.probs)
    if (top && BAD_CLASSES.includes(top)) return 'bad'
    if (top === 'looking_down') return 'warn'
    return 'good'
  }
  const f = frame.features
  if (f && (f.head_top_ratio > HEAD_TOP_LIMIT || f.head_pitch_delta_deg > PITCH_LIMIT)) return 'bad'
  return 'good'
}

export function topClass(probs: Partial<Record<PostureClass, number>>): PostureClass | null {
  let best: PostureClass | null = null
  for (const [k, v] of Object.entries(probs) as [PostureClass, number][]) if (best == null || v > (probs[best] ?? 0)) best = k
  return best
}
