// 서버의 값(소문자 영어 상태, 분 단위 시간)을 화면 표기로 바꾼다.

export const STATE_LABELS: Record<string, string> = {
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
  measuring: '측정 중',
}

export const ISSUE_LABELS: Record<string, string> = {
  posture: '자세',
  co2: 'CO2',
  temperature: '온도',
  humidity: '습도',
  light: '조도',
  sitting: '연속 착석',
  looking_down: '아래 보기',
}

export const SEVERITY_LABELS: Record<string, string> = {
  caution: '주의',
  warning: '경고',
  bad: '나쁨',
}

export const PAUSE_LABELS: Record<string, string> = {
  meeting: '회의 중',
  screen_locked: '화면 잠금',
  user: '사용자가 멈춤',
  camera_unavailable: '카메라 사용 불가',
  break: '휴식 중',
}

// 상태 값 → 색 구분 (good: 초록, warn: 노랑, bad: 빨강, muted: 회색)
export type Tone = 'good' | 'warn' | 'bad' | 'muted'

export function toneOf(state: string | null | undefined): Tone {
  switch (state) {
    case 'normal':
    case 'ok':
    case 'good':
      return 'good'
    case 'caution':
    case 'low':
    case 'high':
    case 'dark':
    case 'bright':
    case 'warning':
      return 'warn'
    case 'ventilate':
    case 'bad':
      return 'bad'
    default:
      return 'muted'
  }
}

export function label(state: string | null | undefined): string {
  return state ? (STATE_LABELS[state] ?? state) : '-'
}

/** 분 → "1시간 52분" 또는 "45분" */
export function minutesText(minutes: number): string {
  const m = Math.round(minutes)
  return m >= 60 ? `${Math.floor(m / 60)}시간 ${m % 60}분` : `${m}분`
}

/** 분 → "01:52" (시:분). minutesText와 같게 반올림한다 */
export function clockText(minutes: number): string {
  const m = Math.max(0, Math.round(minutes))
  return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`
}

/** 마지막 수신 시각 → "14:03:12" (기록 재생 중에는 재생 서버 시각) */
export function timeText(iso: string | null): string {
  return iso ? new Date(iso).toLocaleTimeString('ko-KR', { hour12: false }) : '-'
}

/** 시각 → "14:03" (시:분) */
export function hhmm(iso: string | null): string {
  return iso ? new Date(iso).toLocaleTimeString('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false }) : '-'
}

export function num(value: number | null | undefined, digits = 0): string {
  return value == null ? '-' : value.toLocaleString('ko-KR', { maximumFractionDigits: digits })
}
