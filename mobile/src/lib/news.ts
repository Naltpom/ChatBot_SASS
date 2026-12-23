// « Quoi de neuf » : nouveautés de l'app pas encore vues (point sur la ligne de la feuille « Moi », fenêtre de rappel).
// Lues par les compteurs de l'en-tête (lib/counters.tsx) ; remises à zéro quand la liste ou un article s'ouvre.
import { useSyncExternalStore } from 'react'
import { AppState } from 'react-native'
import type { NewsUnseen } from '../core/socle/news.ts'
import { getNewsUnseen } from './admin-public-api'
import { FEATURES } from './features'

const NONE: NewsUnseen = { unseen: 0, latest: null }
let state = NONE
const listeners = new Set<() => void>()
const set = (next: NewsUnseen) => { state = next; listeners.forEach(fn => fn()) }

/** Relit les nouveautés (lib/counters.tsx : au lancement, toutes les 60 s, au retour dans l'app). */
export function loadNews() {
  if (!FEATURES.whatsNew || AppState.currentState !== 'active') return
  getNewsUnseen().then(set).catch(() => {})
}

/** L'écran est ouvert : plus rien de nouveau (l'API est prévenue par l'écran). */
export const clearNewsUnseen = () => set(NONE)

const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }
const snapshot = () => state

/** Valeur partagée (aucun relevé ici : lib/counters.tsx s'en charge, une seule fois pour toute l'app). */
export function useNewsUnseen(): NewsUnseen {
  return useSyncExternalStore(subscribe, snapshot)
}
