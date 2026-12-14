// Menus de la coque selon l'app ouverte (sans React, testés : home-nav.test.ts).
// Les libellés sont en français ; la coque les traduit avec t().
import type { IconName } from './components/ui'
import { APPS, type AppId } from './core/socle/apps.ts'
import { clipRights, clipTabOf, clipTabs, type ClipRights, type ClipTab } from './core/apps/clip/jobs/clip-access.ts'

/** Lien principal ; `on` reçoit le chemin et la requête (`?vue=`, `?onglet=`) ; pastille : `unread` (non lus) ou
 *  `drafts` (vidéos à valider). */
export type MainItem = {
  to: string; label: string; icon: IconName; on: (path: string, search: string) => boolean; unread?: boolean; drafts?: boolean
}
const at = (...prefixes: string[]) => (path: string) => prefixes.some(p => path.startsWith(p))

/** Vue de /commentaires d'après `?vue=` ; toute autre valeur est la boîte. */
export const commentsView = (search: string) => {
  const v = new URLSearchParams(search).get('vue')
  return v === 'messages' || v === 'keyword' ? v : 'todo'
}

const ALL_CLIP = clipRights({ appsClip: true, admin: true })
/** Rubrique de Clip Maker (/clip-maker) d'après `?onglet=`, comme la page l'ouvre : inconnue ou non permise par
 *  `rights`, c'est « Nouveau ». */
export const clipTab = (search: string, rights: ClipRights = ALL_CLIP) =>
  clipTabOf(new URLSearchParams(search).get('onglet'), rights)

export const PLANNING: MainItem = { to: '/planning', label: 'Planning', icon: 'calendar', on: at('/planning') }
export const STATS: MainItem = { to: '/stats', label: 'Stats', icon: 'chart', on: at('/stats', '/videos') }
export const DRAFTS: MainItem = { to: '/brouillons', label: 'Brouillons', icon: 'clock', on: at('/brouillons', '/brouillon/'), drafts: true }

const inboxView = (view: string, to: string, label: string, icon: IconName): MainItem =>
  ({ to, label, icon, on: (p, s) => p === '/commentaires' && commentsView(s) === view, unread: view === 'todo' })
/** Libellé écrit avec un trait d'union insécable : « Mots-clés » à trait d'union simple est déjà traduit « Tags »
 *  (champ YouTube). */
export const INBOX: MainItem[] = [
  inboxView('todo', '/commentaires', 'Boîte', 'comment'),
  inboxView('keyword', '/commentaires?vue=keyword', 'Mots‑clés', 'bolt'),
  inboxView('messages', '/commentaires?vue=messages', 'Messages', 'text'),
]
export const LABELS: MainItem = { to: '/commentaires/etiquettes', label: 'Étiquettes', icon: 'tag', on: at('/commentaires/etiquettes') }

const CLIP_ROOT = APPS.clip.siteHome
/** Un projet ouvert (/clip-maker/<id>) allume « Projets ». */
const clipItems = (r: ClipRights): Record<ClipTab, MainItem> => ({
  nouveau: { to: CLIP_ROOT, label: 'Nouveau', icon: 'plus', on: (p, s) => p === CLIP_ROOT && clipTab(s, r) === 'nouveau' },
  projets: { to: `${CLIP_ROOT}?onglet=projets`, label: 'Projets', icon: 'folder',
    on: (p, s) => (p === CLIP_ROOT && clipTab(s, r) === 'projets') || p.startsWith(`${CLIP_ROOT}/`) },
  reglages: { to: `${CLIP_ROOT}?onglet=reglages`, label: 'Réglages', icon: 'settings', on: (p, s) => p === CLIP_ROOT && clipTab(s, r) === 'reglages' },
})
export const CLIP: MainItem[] = Object.values(clipItems(ALL_CLIP))
export const CHAIN: MainItem = { to: '/chain', label: 'Automatisations', icon: 'bolt', on: at('/chain') }

type Nav = { side: MainItem[]; left: MainItem[]; fab: boolean; right: MainItem[] }
const only = (items: MainItem[]): Nav => ({ side: items, left: items, fab: false, right: [] })

/** Barre latérale et barre du bas (téléphone, avec « + » au milieu si `fab`) de l'app ouverte. `flags` : étiquettes
 *  ouvertes ; `cmAdmin` : admin de CM (Réglages de Clip Maker). */
export function mainNav(app: AppId, flags: boolean, cmAdmin: boolean): Nav {
  if (app === 'community') return only([...INBOX, ...(flags ? [LABELS] : [])])
  if (app === 'clip') {
    const r = clipRights({ appsClip: true, admin: cmAdmin })
    const items = clipItems(r)
    return only(clipTabs(r).map(x => items[x]))
  }
  if (app === 'chain') return only([CHAIN])
  return { side: [PLANNING, STATS, DRAFTS], left: [PLANNING, STATS], fab: true, right: [DRAFTS] }
}

/** Section « Gérer » (barre latérale) et feuille « Moi » (téléphone) : jamais Brouillons, qui est dans le menu de
 *  Content ; Bibliothèque seulement si Content est disponible. */
export const manageNav = <T extends { to: string }>(items: T[], content: boolean): T[] =>
  items.filter(n => n.to !== '/brouillons' && (content || n.to !== '/bibliotheque'))
