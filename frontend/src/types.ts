import type { PostureClass } from './live/types'

// GET /api/context/current 응답 형식.
// 기준은 backend/app/schemas.py의 ContextOut이고, 설명은 docs/데이터형식.md 4번에 있다.

export type PostureState = 'good' | 'warning' | 'bad' | 'unknown'

// 얼굴 값은 항상 있고, 어깨 값(neck_ratio, shoulder_*)은 어깨가 화면에 보일 때만 있다
export interface PostureFeatures {
  face_scale_ratio: number
  head_top_ratio: number
  head_pitch_delta_deg: number
  neck_ratio: number | null
  shoulder_height_ratio: number | null
  shoulder_tilt_delta_deg: number | null
}

export interface EnvironmentView {
  updated_at: string | null
  co2_ppm: number | null
  co2_state: 'normal' | 'caution' | 'ventilate' | null
  temperature_c: number | null
  temperature_state: 'low' | 'ok' | 'high' | null
  humidity_pct: number | null
  humidity_state: 'low' | 'ok' | 'high' | null
  illuminance_lux: number | null
  light_state: 'dark' | 'ok' | 'bright' | null
}

export interface PostureView {
  updated_at: string | null
  state: PostureState
  since: string | null
  bad_minutes: number
  features: PostureFeatures | null
  // 학습한 자세 모델이 있을 때 (데이터형식 v1.3)
  kind?: PostureClass | null
  bad_kind?: PostureClass | null
  looking_down_minutes?: number
  // 경고 단계까지 남은 시간 (2026-11-24)
  bad_streak_sec?: number
  warning_after_sec?: number | null
  bad_after_sec?: number | null
  class_probs?: Partial<Record<PostureClass, number>> | null
  model?: 'face' | 'face_shoulder' | null
}

export interface SessionView {
  active: boolean
  started_at: string | null
  work_minutes: number
  sitting_minutes: number
  on_break: boolean
  break_count: number
  warning_posture_minutes: number
  bad_posture_minutes: number
  avg_co2_ppm: number | null
  max_co2_ppm: number | null
  avg_temperature_c: number | null
}

export interface Issue {
  type: 'posture' | 'co2' | 'temperature' | 'humidity' | 'light' | 'sitting' | 'looking_down'
  severity: 'caution' | 'warning' | 'bad'
  state: string | null
  since_min: number
  trend: 'improving' | 'steady' | 'worsening'
}

export interface Recommendation {
  action: string
  message: string
  reasons: string[]
  issued_at: string
  cooldown_until: string | null
  intervention_id?: number | null
  rule_id?: string | null
  separate_messages?: string[]
}

export interface ModeView {
  paused: boolean
  pause_reason: 'meeting' | 'screen_locked' | 'user' | 'camera_unavailable' | 'break' | null
  camera_mode: 'continuous' | 'interval' | null
  replay_speed: number | null
  controlled: boolean
  paused_until: string | null
  notify_mode: NotifyMode
}

// 알림 방식: 묶은 알림(행동 하나) / 따로 알림(문제마다). 평가에서 하루씩 번갈아 쓴다
export type NotifyMode = 'combined' | 'separate'

export type ControlReason = 'meeting' | 'user' | 'break'

export interface ConnectionView {
  connected: boolean
  last_seen: string | null
}

export interface ContextOut {
  generated_at: string
  environment: EnvironmentView
  posture: PostureView
  session: SessionView
  outdoor: Record<string, unknown> | null
  issues: Issue[]
  recommendation: Recommendation | null
  mode: ModeView
  connections: { sensor: ConnectionView; camera: ConnectionView }
}

// GET /api/environment/history
export interface EnvironmentPoint {
  received_at: string
  co2_ppm: number | null
  temperature_c: number | null
  humidity_pct: number | null
  illuminance_lux: number | null
}

// GET /api/posture/history (docs/데이터형식.md 2번 형식)
export interface PostureSample {
  captured_at: string
  status: 'ok' | 'no_person' | 'paused' | 'camera_unavailable'
  camera_mode: 'continuous' | 'interval'
  features?: PostureFeatures | null
  bad_prob?: number | null
  label?: 'good' | 'bad' | null
}

export interface OutcomeCounts {
  total: number
  followed: number
  ignored: number
  pending: number
  inappropriate: number
}

// GET /api/interventions/summary
export interface InterventionSummary {
  since: string | null
  overall: OutcomeCounts
  by_action: Record<string, OutcomeCounts>
  by_mode: Record<string, OutcomeCounts>
}

// GET /api/interventions (개입 로그, 최근 것부터)
export interface InterventionRecord {
  id: number
  issued_at: string
  action: string
  rule_id: string
  message: string
  reasons: string[]
  outcome: 'pending' | 'followed' | 'ignored'
  outcome_at: string | null
  notify_mode: NotifyMode
  inappropriate: boolean
  user_response?: 'done' | 'snooze' | null
  user_response_at?: string | null
}
