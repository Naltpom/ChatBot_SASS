// Règles de l'en-tête, sans React (testées : nav-logic.test.ts ; mêmes règles que cm/src/nav.ts).
import { APPS, homeApp, homeMode, openingApp, showPortal, type AppId, type AppsConfig, type AppsPrefs, type HomeMode } from '../core/apps.ts'

/** Ce qui attend, par ligne de la feuille « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; drafts: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar : un simple point quand une nouveauté de « Quoi de neuf » n'est pas lue, rien d'autre.
 *  Invitations, comptes à reconnecter et vidéos à valider sont déjà dans la cloche (Activité) : les répéter sur
 *  l'avatar mettait deux pastilles rouges côte à côte. Leur détail reste sur les lignes de la feuille « Moi ». */
export function avatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Ce que la pastille couvre (libellé accessible de l'avatar). */
export const BADGE_KEYS: (keyof Waiting)[] = ['news']

/** Écrans où le Drive compte (Planning, Bibliothèque, Nouvelle publication, À valider, Comptes) : seuls à ouvrir
 *  l'écran « Connecter votre Google Drive ». Ailleurs (Réglages, Aide, Partage…), rien. Même règle que le site
 *  (cm/src/nav.ts, `driveMatters`). `segments` : ceux d'expo-router. */
export function drivePromptHere(segments: readonly string[]): boolean {
  const [a, b] = segments
  if (a === '(tabs)') return b == null || b === 'index' || b === 'library'
  return a === 'new' || a === 'drafts' || a === 'accounts'
}

/** Onglets où la puce « Afficher : … » apparaît sous le titre (les autres pages montrent tout). */
export const SCOPED_TABS = ['index', 'stats', 'comments', 'inbox', 'messages', 'keyword'] as const

export type TabName = 'index' | 'stats' | 'publish' | 'comments' | 'inbox' | 'messages' | 'keyword' | 'assistant' | 'library'

/** Onglets de la barre du bas selon le mode de la maison. Community seul : Boîte, Messages et Mot-clé à la place
 *  des onglets de Content ; sans les commentaires dans l'app, c'est la barre de Content. `assistant` : l'assistant
 *  remplace la Bibliothèque dans la barre. */
export function visibleTabs(mode: HomeMode, opts: { comments: boolean; assistant: boolean }): Record<TabName, boolean> {
  const community = mode === 'community' && opts.comments
  const content = !community
  return {
    index: content, stats: content, publish: content,
    comments: mode === 'both' && opts.comments,
    inbox: community, messages: community, keyword: community,
    assistant: content && opts.assistant, library: content && !opts.assistant,
  }
}

/** Où s'ouvre une app de cm dans l'app mobile : un onglet de la maison, un écran, ou sa page du site. */
export type AppTarget = { tab: string } | { screen: string } | { site: string }

export function appTarget(id: AppId, apps?: Partial<AppsConfig> | null): AppTarget {
  const home = APPS[id].appHome
  if ('site' in home) return { site: home.site }
  if (!APPS[id].maison) return { screen: home.route }
  // Community seul : l'onglet Commentaires est masqué, la Boîte le remplace.
  if (id === 'community' && homeMode(apps) === 'community') return { tab: '/inbox' }
  return { tab: home.route }
}

/** Ce que l'app ouvre au lancement : le portail, une autre app que la maison, ou rien (la maison reste). */
export function openingTarget(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): AppTarget | null {
  if (showPortal(prefs, apps)) return { screen: '/portal' }
  const id = openingApp(prefs, apps, 'app')
  return id === homeApp(apps) ? null : appTarget(id, apps)
}

/** Route d'arrivée d'un lancement normal : l'onglet Planning, ou la Boîte en Community seul. */
export function launchHome(segments: readonly string[]): boolean {
  const [a, b] = segments
  return a === '(tabs)' && (b == null || b === 'index' || b === 'inbox')
}

/** Routes traversées au lancement sans suivre de lien : route pas encore connue, connexion. */
export const launchNeutral = (segments: readonly string[]): boolean =>
  segments.length === 0 || segments[0] === 'login' || segments[0] === 'auth'
