// Rafraîchissement d'un écran de Clip Maker tant qu'un traitement tourne : seulement app au premier plan, et tout de
// suite au retour au premier plan.
import { useEffect, useRef } from 'react'
import { AppState } from 'react-native'

export function usePoll(fn: () => void | Promise<void>, active: boolean, ms: number): void {
  const latest = useRef(fn)
  useEffect(() => { latest.current = fn })
  useEffect(() => {
    if (!active) return
    let running = false
    const tick = () => {
      if (running || AppState.currentState !== 'active') return
      running = true
      Promise.resolve()
        .then(() => latest.current())
        .catch(() => {})
        .finally(() => { running = false })
    }
    const timer = setInterval(tick, ms)
    const sub = AppState.addEventListener('change', s => { if (s === 'active') tick() })
    return () => { clearInterval(timer); sub.remove() }
  }, [active, ms])
}
