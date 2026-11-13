import type { ContextOut, EnvironmentPoint, InterventionSummary, PostureSample } from './types'
import { usePoll } from './usePoll'
import { Header } from './components/Header'
import { RecommendationBox } from './components/RecommendationBox'
import { EnvironmentCard, PostureCard, WorkTimeCard } from './components/Cards'
import { TrendChart, type Series } from './components/TrendChart'
import { SessionSummary } from './components/SessionSummary'
import { RecentInterventions } from './components/RecentInterventions'
import { useTheme } from './useTheme'
import { useHashRoute } from './useHashRoute'
import { PosturePage } from './pages/PosturePage'
import { CollectPage } from './pages/CollectPage'
import { SettingsPage } from './pages/SettingsPage'

const TREND_MINUTES = 60

// 화면 구성은 docs/figures/fig1(평소), fig2(권고가 있을 때)를 따른다.
function Dashboard({ context, refresh }: { context: ContextOut; refresh: () => void }) {
  const { data: envHistory } = usePoll<EnvironmentPoint[]>(`/api/environment/history?minutes=${TREND_MINUTES}`, 15000)
  const { data: postureHistory } = usePoll<PostureSample[]>(`/api/posture/history?minutes=${TREND_MINUTES}`, 15000)
  const { data: summary } = usePoll<InterventionSummary>('/api/interventions/summary?hours=24', 15000)

  // 기록 재생 중에는 서버 시계가 빠르게 가므로, 그래프의 기준 시각도 서버 시각을 쓴다
  const now = new Date(context.generated_at).getTime()
  const series: Series[] = [
    {
      label: 'CO2',
      unit: 'ppm',
      color: 'var(--breath)',
      minSpan: 200,
      bands: [
        { from: 1000, to: 1500, fill: 'var(--zone-caution)', label: '주의' },
        { from: 1500, fill: 'var(--zone-ventilate)', label: '환기 권장' },
      ],
      points: (envHistory ?? [])
        .filter((p) => p.co2_ppm != null)
        .map((p) => ({ t: new Date(p.received_at).getTime(), v: p.co2_ppm as number })),
    },
    {
      label: '고개 숙임 각도',
      unit: '°, 기준 대비',
      color: 'var(--spine)',
      minSpan: 10,
      points: (postureHistory ?? [])
        .filter((p) => p.features)
        .map((p) => ({ t: new Date(p.captured_at).getTime(), v: p.features!.head_pitch_delta_deg })),
    },
  ]

  return (
    <>
      <RecommendationBox context={context} onRespond={refresh} />
      <div className="grid three">
        <EnvironmentCard context={context} />
        <PostureCard context={context} />
        <WorkTimeCard context={context} />
      </div>
      <div className="grid two">
        <TrendChart series={series} minutes={TREND_MINUTES} now={now} />
        <SessionSummary context={context} summary={summary} />
      </div>
      <RecentInterventions mode={context.mode.notify_mode} onModeChange={refresh} />
    </>
  )
}

export default function App() {
  const { data: context, error, refresh } = usePoll<ContextOut>('/api/context/current', 2000)
  const { theme, toggle } = useTheme()
  const route = useHashRoute()

  return (
    <main>
      <Header context={context} onControlChange={refresh} theme={theme} onToggleTheme={toggle} route={route} />
      {error && <p className="error">서버에 연결할 수 없습니다: {error}</p>}
      {route === '/posture' && <PosturePage context={context} />}
      {route === '/collect' && <CollectPage />}
      {route === '/settings' && <SettingsPage />}
      {route === '/' && context && <Dashboard context={context} refresh={refresh} />}
      {context && (
        <footer>
          {context.mode.replay_speed
            ? `기록 재생 중 (×${context.mode.replay_speed}) · 실제 센서 데이터가 아닙니다`
            : `마지막 갱신 ${new Date(context.generated_at).toLocaleTimeString()}`}
        </footer>
      )}
    </main>
  )
}
