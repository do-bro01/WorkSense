import { useEffect, useRef, useState } from 'react'

const reduceMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** 숫자가 바뀔 때 이전 값에서 새 값까지 부드럽게 움직인다 (ease-out). 움직임 줄이기 설정이면 바로 바꾼다. */
export function useTween(target: number | null | undefined, ms = 650): number | null {
  const [value, setValue] = useState<number | null>(target ?? null)
  const from = useRef<number | null>(target ?? null)

  useEffect(() => {
    if (target == null) {
      from.current = null
      return
    }
    const start = from.current
    let frame = 0
    if (start == null || reduceMotion() || start === target) {
      from.current = target
      frame = requestAnimationFrame(() => setValue(target))
      return () => cancelAnimationFrame(frame)
    }
    const t0 = performance.now()
    const tick = (now: number) => {
      const k = Math.min(1, (now - t0) / ms)
      const v = start + (target - start) * (1 - Math.pow(1 - k, 4))
      from.current = v
      setValue(v)
      if (k < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target, ms])

  // 값이 사라지면 바로 비우고, 첫 값은 기다리지 않고 바로 보여준다
  if (target == null) return null
  return value ?? target
}
