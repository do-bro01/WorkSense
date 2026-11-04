import { useCallback, useEffect, useState } from 'react'

/** url을 intervalMs마다 조회한다. 실패하면 마지막 값을 유지하고 error를 채운다.
 *  refresh()를 부르면 기다리지 않고 바로 다시 조회한다 (버튼을 누른 뒤 등). */
export function usePoll<T>(url: string, intervalMs: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const res = await fetch(url)
        if (!res.ok) throw new Error(`서버 응답 ${res.status}`)
        const body = (await res.json()) as T
        if (alive) {
          setData(body)
          setError(null)
        }
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : String(e))
      }
    }
    load()
    const timer = setInterval(load, intervalMs)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [url, intervalMs, nonce])

  const refresh = useCallback(() => setNonce((n) => n + 1), [])
  return { data, error, refresh }
}
