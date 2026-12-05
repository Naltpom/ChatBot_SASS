// Nombre relevé pour toute l'app : un seul relevé tourne tant qu'au moins un écran l'affiche ; au dernier parti
// (déconnexion comprise), il s'arrête et repart de 0. Sans React ni réseau (testé : unread-store.test.ts).

/** `start` lance le relevé, qui donne chaque nouvelle valeur à `set`, et rend de quoi l'arrêter. */
export type StartCount = (set: (n: number) => void) => () => void

export interface SharedCount { subscribe: (listener: () => void) => () => void; get: () => number }

/** Magasin pour `useSyncExternalStore` ; `enabled` faux : aucun relevé, le nombre reste à 0. */
export function sharedCount(start: StartCount, enabled: () => boolean): SharedCount {
  let count = 0
  let stop: (() => void) | null = null
  const listeners = new Set<() => void>()
  const set = (n: number) => {
    if (n === count) return
    count = n
    listeners.forEach(l => l())
  }
  const subscribe = (listener: () => void) => {
    listeners.add(listener)
    if (enabled() && !stop) stop = start(set)
    return () => {
      listeners.delete(listener)
      if (listeners.size || !stop) return
      stop()
      stop = null
      count = 0
    }
  }
  return { subscribe, get: () => count }
}
