// « Quoi de neuf » : nouveautés pas encore vues (pastille du menu de l'avatar, fenêtre de rappel). Lues à l'ouverture, au
// retour sur l'onglet et au changement de page, une fois par minute au plus ; remises à zéro quand la page s'ouvre.
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { reminderShown, type NewsUnseen } from '../../../core/socle/news.ts'
import { getNewsUnseen } from '../../../lib/admin-public-api'
import { WHATS_NEW_ENABLED } from '../../../lib/features'

const NONE: NewsUnseen = { unseen: 0, latest: null }
const EVERY_MS = 60_000
let state = NONE
let readAt = 0
const listeners = new Set<() => void>()
const set = (next: NewsUnseen) => { state = next; listeners.forEach(fn => fn()) }

function load() {
  if (!WHATS_NEW_ENABLED || document.hidden || Date.now() - readAt < EVERY_MS) return
  readAt = Date.now()
  getNewsUnseen().then(set).catch(() => {})
}

/** La page est ouverte : plus rien de nouveau (l'API est prévenue par la page). */
export const clearNewsUnseen = () => set(NONE)

const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn) } }
const snapshot = () => state

export function useNewsUnseen(page: string): NewsUnseen {
  useEffect(() => { load() }, [page])
  useEffect(() => {
    document.addEventListener('visibilitychange', load)
    return () => document.removeEventListener('visibilitychange', load)
  }, [])
  return useSyncExternalStore(subscribe, snapshot)
}

/** Nouveauté à proposer sur cette page, et la fermeture (jusqu'au changement de page suivant). */
export function useNewsReminder(news: NewsUnseen, page: string) {
  const [closedOn, setClosedOn] = useState<string | null>(null)
  if (closedOn !== null && closedOn !== page) setClosedOn(null)
  const close = useCallback(() => setClosedOn(page), [page])
  return { shown: reminderShown(news, page, closedOn, page.startsWith('/quoi-de-neuf')), close }
}
