import { useCallback, useState } from 'react'

export type Theme = 'light' | 'dark'
const KEY = 'worksense-theme'

// index.html의 스크립트가 처음 테마를 정해 둔다. 여기서는 바꾸고 기억만 한다.
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() =>
    document.documentElement.dataset.theme === 'light' ? 'light' : 'dark',
  )
  const toggle = useCallback(() => {
    setTheme((prev) => {
      const next: Theme = prev === 'dark' ? 'light' : 'dark'
      document.documentElement.dataset.theme = next
      try {
        localStorage.setItem(KEY, next)
      } catch {
        // 저장할 수 없어도 이번 화면에서는 바뀐다
      }
      return next
    })
  }, [])
  return { theme, toggle }
}
