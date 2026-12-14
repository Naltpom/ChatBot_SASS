// Règles de la coque, sans React (testées : nav.test.ts) : titre de la page dans la barre du haut et dans l'onglet,
// retour sur téléphone, pastille de l'avatar. Titres et retours viennent des manifestes des apps (apps/index.ts) ;
// les libellés sont en français, la coque les traduit avec t().
import { matchPath } from 'react-router-dom'
import { APPS } from '../apps/index.ts'
import type { AppManifest, AppRoute } from '../apps/define.ts'

/** Adresses de la coque elle-même (hors apps) : portail, accueil, pages de connexion. */
const SHELL: AppRoute[] = [
  { path: '/apps', title: 'Tes apps', tabTitle: 'Tes apps' }, { path: '/', tabTitle: 'Planning' },
  { path: '/bienvenue', tabTitle: 'Bienvenue' }, { path: '/politique-ia', tabTitle: 'Politique IA' },
  { path: '/connexion', tabTitle: 'Connexion' }, { path: '/inscription', tabTitle: 'Créer un compte' },
  { path: '/mot-de-passe-oublie', tabTitle: 'Mot de passe oublié' }, { path: '/confirmer-email', tabTitle: 'Confirmer mon adresse e-mail' },
  { path: '/avis', tabTitle: 'Donner mon avis' },
]

interface Entry { route: AppRoute; path: string; app: AppManifest | null; rank: number }

const join = (base: string, path: string) => (path.startsWith('/') ? path : `${base.replace(/\/$/, '')}/${path}`)
const rankOf = (path: string) => path.split('/').filter(Boolean)
  .reduce((n, seg) => n + (seg === '*' ? 0 : seg.endsWith('?') ? 1 : seg.startsWith(':') ? 2 : 3), 0)

function flatten(routes: AppRoute[], app: AppManifest | null, base = ''): Entry[] {
  return routes.flatMap(route => {
    const path = route.index ? base : join(base, route.path ?? '')
    return [{ route, path, app, rank: rankOf(path) }, ...flatten(route.children ?? [], app, path)]
  })
}
const ENTRIES = [...flatten(SHELL, null), ...APPS.flatMap(app => flatten(app.routes, app))].sort((a, b) => b.rank - a.rank)

/** Adresses de routes qui couvrent `path` (elle-même ou une adresse au-dessus), de la plus précise à la moins précise. */
function covering(path: string): Entry[] {
  return ENTRIES.filter(e => e.path !== '/' && !(e.path.endsWith('/*') && path.replace(/\/$/, '') === e.path.slice(0, -2))
    && matchPath({ path: e.path, end: false }, path))
}
const under = (path: string, p: string) => path === p || path.startsWith(`${p}/`)
const hidden = (e: Entry, superadmin: boolean) => !superadmin && !!e.app?.superadminOnly

/** Titre de la page (en français), ou null pour une adresse inconnue. L'administration, pour qui n'est pas
 *  superadmin (`superadmin` faux), est une adresse inconnue : ni titre ni retour (la page dit « Page introuvable »). */
export function pageTitle(path: string, superadmin = true): string | null {
  const e = covering(path).find(c => c.route.title)
  return !e || hidden(e, superadmin) ? null : e.route.title ?? null
}

/** Titre de l'onglet pour cette adresse exacte, ou null. */
export function tabTitle(path: string): string | null {
  return ENTRIES.find(e => e.route.tabTitle && matchPath({ path: e.path, end: true }, path))?.route.tabTitle ?? null
}

/** Page « dans » une autre sur téléphone : la flèche de retour remplace le logo. */
export function backTo(path: string, superadmin = true): string | null {
  for (const e of covering(path)) {
    const { back } = e.route
    const to = back === undefined ? e.app?.backOf?.(path) ?? null
      : typeof back === 'string' ? back : back(matchPath({ path: e.path, end: false }, path)?.params ?? {})
    if (to !== null) return hidden(e, superadmin) ? null : to
  }
  return null
}

/** Libellé accessible de la flèche de retour (en français) : il nomme la page où elle mène, ou dit seulement
 *  « Retour » pour une destination sans nom connu. */
export function backLabel(back: string): string {
  const exact = APPS.map(a => a.backLabels?.[back]).find(Boolean)
  if (exact) return exact
  const e = ENTRIES.find(x => matchPath({ path: x.path, end: true }, back))
  return e?.route.backLabel ?? 'Retour'
}

/** Ce qui attend, par ligne du menu « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar (téléphone et ordinateur) : un point quand une nouveauté de « Quoi de neuf » n'est pas lue.
 *  Invitations et comptes à reconnecter sont dans la cloche et sur leur ligne du menu « Moi » ; les vidéos à valider
 *  sur Brouillons. Même règle dans l'app (mobile/src/lib/nav-logic.ts). */
export function avatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Ordinateur : même règle que le téléphone (gardé pour les appels existants). */
export const desktopAvatarBadge = avatarBadge

/** Ce que la pastille couvre (libellé accessible de l'avatar). */
export function badgeKeys(): (keyof Waiting)[] {
  return ['news']
}

/** Pages où le stockage compte (publier, préparer, ranger des vidéos, comptes) : seules à montrer le bandeau
 *  « stockage presque plein / plein ». Ailleurs (Réglages, Aide, Partage, Administration…), rien. Même règle dans
 *  l'app (mobile/src/lib/nav-logic.ts, `drivePromptHere`). */
const DRIVE_PAGES = ['/planning', '/nouvelle', '/brouillon', '/brouillons', '/a-valider', '/bibliotheque', '/comptes']
export function driveMatters(path: string): boolean {
  return path === '/' || DRIVE_PAGES.some(p => under(path, p))
}
