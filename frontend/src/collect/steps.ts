// 데이터 수집 순서와 안내 문구 (설계 2026-11-13 7장 데이터 수집)
// 구도마다 기준 자세 30초 → 자세 5가지 60초 (2026-11-13: 90초에서 줄임, 한 사람 약 18분). 자세 이름은 posture/dataset.py의 SEGMENT_POSES와 같다.

export type Framing = 'shoulders' | 'head_only'
export type SegmentPose = 'baseline' | 'good' | 'closer' | 'neck_forward' | 'slouch' | 'looking_down'

export const FRAMINGS_IN_ORDER: Framing[] = ['shoulders', 'head_only']
export const POSES_IN_ORDER: SegmentPose[] = ['baseline', 'good', 'closer', 'neck_forward', 'slouch', 'looking_down']

export const SEGMENT_SEC: Record<SegmentPose, number> = {
  baseline: 30,
  good: 60,
  closer: 60,
  neck_forward: 60,
  slouch: 60,
  looking_down: 60,
}
export const COUNTDOWN_SEC = 3
// 화면 확인용 (?fast=1): 구간 2초, 카운트다운 1초
export const FAST_SEGMENT_SEC = 2
export const FAST_COUNTDOWN_SEC = 1

export const FRAMING_GUIDE: Record<Framing, { title: string; body: string }> = {
  shoulders: {
    title: '구도 A · 어깨가 보이게',
    body: '노트북 화면을 평소 각도로 두고, 아래 화면에 어깨선까지 잡히는지 확인해 주세요.',
  },
  head_only: {
    title: '구도 B · 머리만 나오게',
    body:
      '이번에는 앉는 높이를 바꿔 주세요. 의자 높이를 바꾸거나 노트북 아래에 책을 받쳐 주세요. 그다음 화면을 뒤로 조금 젖히거나 가까이 앉아서 머리만 나오게 해 주세요. 어깨선이 잡히지 않으면 됩니다.',
  },
}

export const POSE_GUIDE: Record<SegmentPose, { title: string; body: string }> = {
  baseline: {
    title: '기준 자세',
    body: '평소 작업하는 거리에서 바르게 앉아 화면을 정면으로 보세요. 30초 동안 그대로 있어 주세요.',
  },
  good: {
    title: '바른 자세',
    body: '기준 자세처럼 바르게 앉아 평소처럼 화면을 보세요. 화면 여기저기를 봐도 괜찮습니다. 기록 중에 화면 각도를 바꾸라는 안내가 두 번 나옵니다.',
  },
  closer: {
    title: '화면에 다가가기',
    body: '등은 편 채로 화면 쪽으로 몸을 조금 가까이 가져가세요. 작은 글씨를 읽을 때처럼 하면 됩니다. 중간에 화면 각도 안내가 나옵니다.',
  },
  neck_forward: {
    title: '목 빼기',
    body: '어깨는 그대로 두고 턱을 화면 쪽으로 내밀어 주세요. 평소 집중할 때 나오는 모습이면 됩니다. 중간에 화면 각도 안내가 나옵니다.',
  },
  slouch: {
    title: '상체 숙이기',
    body: '등을 둥글게 하고 상체 전체를 화면 쪽으로 숙여 주세요. 피곤할 때 앉는 모습입니다. 중간에 화면 각도 안내가 나옵니다.',
  },
  looking_down: {
    title: '아래 보기 (필기)',
    body: '시작하기 전에 화면 각도를 지금과 조금 다르게 바꿔 두세요. 그다음 노트에 아무 문장이나 천천히 적어 주세요. 화면을 보지 않아도 끝나면 소리로 알려 드립니다.',
  },
}

// 기록 중 화면 각도 바꾸기 (2026-11-13 맥북 실험: 화면을 조금만 젖히거나 세워도 규칙 판정이 뒤집혔다).
// 같은 자세를 여러 각도로 담아 모델이 "각도가 바뀐 것"과 "자세가 바뀐 것"을 구별하게 한다.
// 기준 자세는 흔들리면 안 되고, 아래 보기는 화면을 보지 않으므로 뺀다.
const ANGLE_TIPS: [number, number, string][] = [
  [0.3, 0.45, '화면을 조금 뒤로 젖혀 주세요. 자세는 그대로 두세요.'],
  [0.63, 0.78, '화면을 조금 앞으로 세워 주세요. 자세는 그대로 두세요.'],
]

/** 기록 진행 비율(0~1)에 따라 보여 줄 각도 안내. 없으면 null. */
export function angleTip(pose: SegmentPose, fraction: number): string | null {
  if (pose === 'baseline' || pose === 'looking_down') return null
  return ANGLE_TIPS.find(([from, to]) => fraction >= from && fraction < to)?.[2] ?? null
}

export interface Step {
  framing: Framing
  pose: SegmentPose
}

export function stepKey(s: Step): string {
  return `${s.framing}/${s.pose}`
}

export const ALL_STEPS: Step[] = FRAMINGS_IN_ORDER.flatMap((framing) => POSES_IN_ORDER.map((pose) => ({ framing, pose })))

/** 아직 끝내지 않은 첫 구간. 다 끝냈으면 null. */
export function nextStep(done: Record<string, number>): Step | null {
  return ALL_STEPS.find((s) => !(stepKey(s) in done)) ?? null
}

export const PARTICIPANT_RE = /^P[0-9]{1,3}$/
