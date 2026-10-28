import type { ContextOut } from '../types'
import { ISSUE_LABELS, SEVERITY_LABELS } from '../format'

// 지금 할 행동 하나. 권고가 없으면 남아 있는 문제만 작게 보여준다.
export function RecommendationBox({ context }: { context: ContextOut }) {
  const rec = context.recommendation
  if (rec) {
    return (
      <section className="alert" aria-live="polite">
        <p className="alert-main">{rec.message}</p>
        {rec.reasons.length > 0 && <p className="alert-why">{rec.reasons.join(' · ')}</p>}
      </section>
    )
  }
  if (context.issues.length === 0) return null
  return (
    <section className="notice">
      {context.mode.paused ? '일시정지 중이라 권고를 보류합니다. ' : ''}
      {context.issues
        .map((i) => `${ISSUE_LABELS[i.type]} ${SEVERITY_LABELS[i.severity]}${i.trend === 'worsening' ? '(악화 중)' : ''}`)
        .join(' · ')}
    </section>
  )
}
