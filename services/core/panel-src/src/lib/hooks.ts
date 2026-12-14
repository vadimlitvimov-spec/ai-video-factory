import { useEffect, useRef, useState } from 'react'
import { api } from './api'

// Polls a JSON endpoint; keeps the last good answer when a refresh fails.
export function usePoll<T>(path: string | null, every = 8000) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const tick = useRef(0)
  useEffect(() => {
    if (!path) return
    let alive = true, timer: ReturnType<typeof setTimeout>
    const id = ++tick.current
    const load = async () => {
      try { const d = await api<T>(path); if (alive && id === tick.current) { setData(d); setError(null) } }
      catch (e: any) { if (alive) setError(e.message) }
      if (alive) timer = setTimeout(load, every)
    }
    load()
    return () => { alive = false; clearTimeout(timer) }
  }, [path, every])
  return { data, error, reload: () => api<T>(path!).then(setData) }
}

export function useHashRoute() {
  const read = () => (location.hash.replace(/^#\/?/, '') || 'own-broll')
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const on = () => setRoute(read())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return route
}
