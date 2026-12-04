// Barres principales de la coque selon les apps de la maison ouvertes (sans React, testées : home-nav.test.ts).
// Les libellés sont en français ; la coque les traduit avec t().
import type { IconName } from './components/ui'
import type { HomeMode } from './core/apps.ts'

/** Lien principal ; `on` reçoit le chemin et la vue de /commentaires (`?vue=`) ; `unread` : compteur des non lus. */
export type MainItem = { to: string; label: string; icon: IconName; on: (path: string, view: string) => boolean; unread?: boolean }
const at = (...prefixes: string[]) => (path: string) => prefixes.some(p => path.startsWith(p))
export const PLANNING: MainItem = { to: '/planning', label: 'Planning', icon: 'calendar', on: at('/planning') }
export const STATS: MainItem = { to: '/stats', label: 'Stats', icon: 'chart', on: at('/stats', '/videos') }
export const COMMENTS: MainItem = { to: '/commentaires', label: 'Commentaires', icon: 'comment', on: at('/commentaires'), unread: true }
export const LIBRARY: MainItem = { to: '/bibliotheque', label: 'Bibliothèque', icon: 'folder', on: at('/bibliotheque') }
export const DRAFTS: MainItem = { to: '/brouillons', label: 'Brouillons', icon: 'clock', on: at('/brouillons') }
const inboxView = (view: string, to: string, label: string, icon: IconName): MainItem =>
  ({ to, label, icon, on: (p, v) => p === '/commentaires' && v === view, unread: view === 'todo' })
export const INBOX: MainItem[] = [
  inboxView('todo', '/commentaires', 'Boîte', 'comment'),
  inboxView('messages', '/commentaires?vue=messages', 'Messages', 'text'),
  inboxView('keyword', '/commentaires?vue=keyword', 'Mot-clé', 'bolt'),
]
export const LABELS: MainItem = { to: '/commentaires/etiquettes', label: 'Étiquettes', icon: 'tag', on: at('/commentaires/etiquettes') }

/** Vue de /commentaires d'après `?vue=` ; toute autre valeur est la boîte. */
export const commentsView = (search: string) => {
  const v = new URLSearchParams(search).get('vue')
  return v === 'messages' || v === 'keyword' ? v : 'todo'
}

/** Barre latérale et barre du bas (téléphone, avec « + » au milieu si `fab`) selon les apps de la maison ouvertes.
 *  Le reste est rangé dans la feuille « Moi » de l'avatar. */
export function mainNav(mode: HomeMode, flags: boolean): { side: MainItem[]; left: MainItem[]; fab: boolean; right: MainItem[] } {
  if (mode === 'community') {
    const items = [...INBOX, ...(flags ? [LABELS] : [])]
    return { side: items, left: items, fab: false, right: [] }
  }
  if (mode === 'content') return { side: [PLANNING, STATS], left: [PLANNING, STATS], fab: true, right: [LIBRARY, DRAFTS] }
  return { side: [PLANNING, STATS, COMMENTS], left: [PLANNING, STATS], fab: true, right: [COMMENTS, LIBRARY] }
}
