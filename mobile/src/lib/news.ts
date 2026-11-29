// « Quoi de neuf » : nombre de nouveautés de l'app pas encore vues (point sur la ligne de la feuille « Moi »).
// Lu à l'ouverture de l'app et à chaque retour dedans ; remis à zéro quand l'écran whats-new s'ouvre.
import { useEffect, useState } from 'react'
import { AppState } from 'react-native'
import { getNewsUnseen } from './api-admin'
import { FEATURES } from './features'

let unseen = 0
const listeners = new Set<(n: number) => void>()
const set = (n: number) => { unseen = n; listeners.forEach(fn => fn(n)) }

function load() {
  if (!FEATURES.whatsNew || AppState.currentState !== 'active') return
  getNewsUnseen().then(r => set(r.unseen)).catch(() => {})
}

/** L'écran est ouvert : plus rien de nouveau (l'API est prévenue par l'écran). */
export const clearNewsUnseen = () => set(0)

export function useNewsUnseen(): number {
  const [n, setN] = useState(unseen)
  useEffect(() => {
    listeners.add(setN)
    load()
    const app = AppState.addEventListener('change', s => { if (s === 'active') load() })
    return () => { listeners.delete(setN); app.remove() }
  }, [])
  return n
}
