// « Quoi de neuf » : nombre de nouveautés de l'app pas encore vues (point sur la ligne de la feuille « Moi »).
// Lu par les compteurs de l'en-tête (lib/counters.tsx) ; remis à zéro quand l'écran whats-new s'ouvre.
import { useSyncExternalStore } from 'react'
import { AppState } from 'react-native'
import { getNewsUnseen } from './admin-public-api'
import { FEATURES } from './features'

let unseen = 0
const listeners = new Set<(n: number) => void>()
const set = (n: number) => { unseen = n; listeners.forEach(fn => fn(n)) }

/** Relit le nombre (lib/counters.tsx : au lancement, toutes les 60 s, au retour dans l'app). */
export function loadNews() {
  if (!FEATURES.whatsNew || AppState.currentState !== 'active') return
  getNewsUnseen().then(r => set(r.unseen)).catch(() => {})
}

/** L'écran est ouvert : plus rien de nouveau (l'API est prévenue par l'écran). */
export const clearNewsUnseen = () => set(0)

const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }
const snapshot = () => unseen

/** Valeur partagée (aucun relevé ici : lib/counters.tsx s'en charge, une seule fois pour toute l'app). */
export function useNewsUnseen(): number {
  return useSyncExternalStore(subscribe, snapshot)
}
