import { useState } from 'react'
import type { ContextOut } from '../types'
import { PAUSE_LABELS } from '../format'
import { postLive, useLiveStream } from '../useLiveStream'
import { LiveCanvas } from '../live/LiveCanvas'
import { ModelPanel } from '../live/ModelPanel'
import type { CalibrationEvent, LiveFrame } from '../live/types'

const VIDEO_KEY = 'ws.liveVideo'

function loadVideo(): boolean {
  try {
    return localStorage.getItem(VIDEO_KEY) === '1'
  } catch {
    return false
  }
}

function saveVideo(on: boolean) {
  try {
    localStorage.setItem(VIDEO_KEY, on ? '1' : '0')
  } catch {
    // 저장할 수 없어도 이번 화면에서는 바뀐다
  }
}

/** 캔버스 위에 덮는 상태 안내. 그릴 수 있는 점이 있으면 null. */
function Overlay({ connection, frame, onCalibrate }: { connection: string; frame: LiveFrame | null; onCalibrate: () => void }) {
  if (connection === 'offline')
    return (
      <div className="live-overlay">
        <p className="live-overlay-title">자세 분석이 꺼져 있습니다</p>
        <p>`uv run python scripts/run.py`로 켜면 여기에 보입니다.</p>
      </div>
    )
  if (!frame) return <div className="live-overlay"><p>카메라를 켜는 중…</p></div>
  if (frame.status === 'paused')
    return (
      <div className="live-overlay">
        <p className="live-overlay-title">{PAUSE_LABELS[frame.pause_reason ?? ''] ?? '일시정지'}</p>
        <p>멈춘 동안은 카메라를 닫아 둡니다.</p>
      </div>
    )
  if (frame.status === 'camera_unavailable')
    return (
      <div className="live-overlay">
        <p className="live-overlay-title">카메라를 열 수 없습니다</p>
        <p>다른 앱(줌·팀즈)이 쓰고 있는지 확인해 주세요. 1분 뒤 다시 엽니다.</p>
      </div>
    )
  if (frame.status === 'waiting_calibration')
    return (
      <div className="live-overlay corner">
        <p className="live-overlay-title">바른 자세 기준을 먼저 등록해 주세요</p>
        <button className="primary-btn" onClick={onCalibrate}>기준 자세 등록</button>
      </div>
    )
  if (frame.status === 'no_person') return <div className="live-overlay corner"><p>얼굴을 찾지 못했습니다</p></div>
  return null
}

function CalibrationOverlay({ ev, onClose }: { ev: CalibrationEvent; onClose: () => void }) {
  if (ev.phase === 'countdown')
    return (
      <div className="live-overlay cal">
        <p className="cal-count">{Math.ceil(ev.left)}</p>
        <p>평소 작업하는 거리에서 바르게 앉아 화면을 정면으로 보세요.</p>
      </div>
    )
  if (ev.phase === 'recording')
    return (
      <div className="live-overlay cal bottom">
        <p className="live-overlay-title">기록 중 · {Math.ceil(ev.left)}초 남음</p>
        <span className="cal-track"><span className="cal-fill" style={{ transform: `scaleX(${Math.min(1, 1 - ev.left / 30)})` }} /></span>
      </div>
    )
  return (
    <div className="live-overlay cal bottom">
      <p className="live-overlay-title">{ev.phase === 'done' ? '기준 자세를 등록했습니다' : '등록하지 못했습니다'}</p>
      {ev.message && <p>{ev.message}</p>}
      <button className="text-btn" onClick={onClose}>닫기</button>
    </div>
  )
}

export function PosturePage({ context }: { context: ContextOut | null }) {
  const [video, setVideo] = useState(loadVideo)
  const { status, hello, frame, calibration, clearCalibration } = useLiveStream(video)
  const [error, setError] = useState<string | null>(null)

  const toggleVideo = () => {
    setVideo((v) => {
      saveVideo(!v)
      return !v
    })
  }
  const calibrate = async () => {
    setError(null)
    clearCalibration()
    const res = await postLive('/calibrate')
    if (!res.ok) setError(res.status === 409 ? '이미 등록 중입니다.' : String(res.data.detail ?? '요청하지 못했습니다'))
  }

  return (
    <section className="card live-card rise">
      <div className="card-head live-head">
        <h2>자세 인식 라이브 뷰</h2>
        <div className="live-actions">
          <button
            role="switch"
            aria-checked={video}
            aria-label="영상 보기"
            className={`switch${video ? ' on' : ''}`}
            onClick={toggleVideo}
          >
            <span className="switch-knob" aria-hidden="true" />
            <span>영상 보기</span>
          </button>
          <button className="text-btn" onClick={calibrate} disabled={status !== 'open'}>
            기준 자세 다시 잡기
          </button>
        </div>
      </div>
      <div className="live-body">
        <div className="live-stage">
          <LiveCanvas hello={hello} frame={frame} showVideo={video} />
          {calibration ? (
            <CalibrationOverlay ev={calibration} onClose={clearCalibration} />
          ) : (
            <Overlay connection={status} frame={frame} onCalibrate={calibrate} />
          )}
        </div>
        <ModelPanel frame={frame} context={context} />
      </div>
      {error && <p className="error">{error}</p>}
      <p className="live-foot">
        {frame?.model
          ? '구글 MediaPipe가 찾은 얼굴·어깨 점으로 직접 학습한 모델이 자세를 판정합니다.'
          : frame?.status === 'ok'
            ? '구글 MediaPipe가 찾은 얼굴·어깨 점으로 판정합니다. 학습한 모델이 없어 지금은 규칙(이마 높이·고개 각도)을 씁니다.'
            : '구글 MediaPipe가 찾은 얼굴·어깨 점으로 자세를 판정합니다.'}{' '}
        점선은 등록한 바른 자세입니다.
        {video ? ' 영상은 이 화면에만 보이고 저장하지 않습니다.' : ' 영상은 꺼져 있습니다. 점 좌표만 보입니다.'}
      </p>
    </section>
  )
}
