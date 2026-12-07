import { useEffect, useState } from 'react'

/** Vrai si la requête média correspond (ex. '(min-width: 1024px)'). */
export function useMedia(query: string): boolean {
  const get = () => typeof window !== 'undefined' && !!window.matchMedia?.(query).matches
  const [m, setM] = useState(get)
  useEffect(() => {
    const mq = window.matchMedia(query)
    const on = () => setM(mq.matches)
    on()
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [query])
  return m
}
export const useDesktop = () => useMedia('(min-width: 1024px)')

export function useNow(ms: number): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const h = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(h)
  }, [ms])
  return now
}

export function useChanged(...values: unknown[]): boolean {
  const [seen, setSeen] = useState(values)
  const changed = seen.length !== values.length || seen.some((v, i) => !Object.is(v, values[i]))
  if (changed) setSeen(values)
  return changed
}

export function useChangedOrMount(...values: unknown[]): boolean {
  const [seen, setSeen] = useState<unknown[] | null>(null)
  const changed = seen === null || seen.length !== values.length || seen.some((v, i) => !Object.is(v, values[i]))
  if (changed) setSeen(values)
  return changed
}
