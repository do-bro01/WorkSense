import { useEffect, useState } from 'react'

export type Route = '/' | '/posture' | '/collect' | '/settings'
const ROUTES: Route[] = ['/', '/posture', '/collect', '/settings']

function current(): Route {
  const path = window.location.hash.replace(/^#/, '').split('?')[0] || '/'
  return (ROUTES as string[]).includes(path) ? (path as Route) : '/'
}

/** 해시 경로(#/posture 등)로 화면을 나눈다. 라우터 라이브러리는 쓰지 않는다. */
export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(current)
  useEffect(() => {
    const onChange = () => setRoute(current())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
