// 자세 분석 프로세스의 라이브 뷰 서버(SSE)가 보내는 값 (설계 2026-11-13 4.2, posture/live.py)

// 2026-11-16: 상체 숙이기(slouch)는 목 빼기로 합쳤다 (정면 카메라로 구별되지 않음)
export type PostureClass = 'good' | 'closer' | 'neck_forward' | 'looking_down'

export const POSTURE_CLASSES: PostureClass[] = ['good', 'closer', 'neck_forward', 'looking_down']

export const CLASS_LABELS: Record<PostureClass, string> = {
  good: '바른 자세',
  closer: '화면에 다가가기 (바른 자세로)',
  neck_forward: '거북목 (나쁜 자세)',
  looking_down: '아래 보기',
}

export const BAD_CLASSES: PostureClass[] = ['neck_forward']

export interface LiveBaseline {
  face_scale: number
  head_top: number
  head_pitch_deg: number
  neck?: number
  shoulder_height?: number
  shoulder_tilt_deg?: number
}

export interface LiveHello {
  connections?: Record<string, [number, number][]>
  baseline?: LiveBaseline | null
}

export type LiveStatus = 'ok' | 'no_person' | 'paused' | 'camera_unavailable' | 'waiting_calibration'

export interface LiveModel {
  name: 'face' | 'face_shoulder'
  probs: Partial<Record<PostureClass, number>>
}

export interface LiveFrame {
  t: string
  status: LiveStatus
  pause_reason?: string | null
  image: { w: number; h: number } | null
  face: [number, number, number][] | null
  pose: [number, number, number, number][] | null
  features: Record<string, number> | null
  baseline: LiveBaseline | null
  model: LiveModel | null
  jpeg?: string
}

export interface CalibrationEvent {
  phase: 'countdown' | 'recording' | 'done' | 'failed'
  left: number
  frames: number
  total?: number
  calibration_id?: number
  message?: string
}
