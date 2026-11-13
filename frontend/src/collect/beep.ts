// 기록 시작·끝을 알리는 짧은 소리. 아래 보기(필기) 중에는 화면을 보지 않으므로 소리가 필요하다.
// 브라우저는 사용자가 누른 뒤에만 소리를 낼 수 있어서, "시작" 버튼을 누를 때 AudioContext를 만든다.

let ctx: AudioContext | null = null

export function unlockAudio() {
  try {
    ctx ??= new AudioContext()
    if (ctx.state === 'suspended') void ctx.resume()
  } catch {
    ctx = null // 소리를 못 내도 수집은 된다
  }
}

/** high면 높은 음 두 번(끝), 아니면 낮은 음 한 번(시작) */
export function beep(kind: 'start' | 'end') {
  if (!ctx) return
  const tones = kind === 'start' ? [660] : [880, 880]
  tones.forEach((freq, i) => {
    const osc = ctx!.createOscillator()
    const gain = ctx!.createGain()
    const t0 = ctx!.currentTime + i * 0.22
    osc.frequency.value = freq
    gain.gain.setValueAtTime(0.0001, t0)
    gain.gain.exponentialRampToValueAtTime(0.25, t0 + 0.02)
    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.15)
    osc.connect(gain).connect(ctx!.destination)
    osc.start(t0)
    osc.stop(t0 + 0.16)
  })
}
