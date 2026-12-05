// Règles de l'en-tête et de la barre du bas, sans React (testées : nav-logic.test.ts ; mêmes règles que cm/src/nav.ts
// et cm/src/home-nav.ts).
import { APPS, homeApp, openingApp, showPortal, type AppId, type AppsConfig, type AppsPrefs } from '../core/apps.ts'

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

/** Écrans où le Drive compte (Planning, Bibliothèque, Nouvelle publication, Brouillons, Comptes) : seuls à ouvrir
 *  l'écran « Connecter votre Google Drive ». Ailleurs (Réglages, Aide, Partage…), rien. Même règle que le site
 *  (cm/src/nav.ts, `driveMatters`). `segments` : ceux d'expo-router. */
export function drivePromptHere(segments: readonly string[]): boolean {
  const [a, b] = segments
  if (a === '(tabs)') return b == null || b === 'index' || b === 'library' || b === 'drafts'
  return a === 'new' || a === 'accounts'
}

/** Onglets où la puce « Afficher : … » apparaît sous le titre (les autres pages montrent tout). */
export const SCOPED_TABS = ['index', 'stats', 'drafts', 'comments', 'inbox', 'messages', 'keyword'] as const

export type TabName = 'index' | 'stats' | 'publish' | 'drafts' | 'comments' | 'inbox' | 'messages' | 'keyword' | 'assistant'
  | 'library' | 'clip'

/** Icônes de la barre, toutes présentes dans `IconName` (ui/icons.ts). */
export type BarIcon = 'calendar' | 'chart' | 'plus' | 'clock' | 'star' | 'comment' | 'search' | 'users' | 'video' | 'grid'
  | 'settings'

/** Une entrée de la barre du bas : route du groupe (tabs), adresse ouverte, libellé français (clé de traduction),
 *  icône et pastille (`drafts` : vidéos à valider, `unread` : commentaires non lus). */
export interface BarEntry { name: TabName; href: string; label: string; icon: BarIcon; badge: 'drafts' | 'unread' | null }

const ASSISTANT: BarEntry = { name: 'assistant', href: '/assistant', label: 'Assistant', icon: 'star', badge: null }

const BARS: Record<'content' | 'community' | 'clip', BarEntry[]> = {
  content: [
    { name: 'index', href: '/', label: 'Planning', icon: 'calendar', badge: null },
    { name: 'stats', href: '/stats', label: 'Stats', icon: 'chart', badge: null },
    { name: 'publish', href: '/publish', label: 'Planifier', icon: 'plus', badge: null },
    { name: 'drafts', href: '/drafts', label: 'Brouillons', icon: 'clock', badge: 'drafts' },
  ],
  community: [
    { name: 'inbox', href: '/inbox', label: 'Boîte', icon: 'comment', badge: 'unread' },
    { name: 'keyword', href: '/keyword', label: 'Mots‑clés', icon: 'search', badge: null },
    { name: 'messages', href: '/messages', label: 'Messages', icon: 'users', badge: null },
  ],
  clip: [
    { name: 'clip', href: '/clip', label: 'Nouveau', icon: 'video', badge: null },
    { name: 'clip', href: '/clip?onglet=projets', label: 'Projets', icon: 'grid', badge: null },
    { name: 'clip', href: '/clip?onglet=reglages', label: 'Réglages', icon: 'settings', badge: null },
  ],
}

/** Barre du bas de l'app ouverte, Assistant en dernier s'il est disponible (jamais la Bibliothèque à sa place).
 *  Community sans les commentaires dans l'app, et Chain, qui s'ouvre en écran poussé : la barre de Content. */
export function appBar(app: AppId, opts: { assistant: boolean; comments: boolean }): BarEntry[] {
  const bar = app === 'clip' ? BARS.clip : app === 'community' && opts.comments ? BARS.community : BARS.content
  return (opts.assistant ? [...bar, ASSISTANT] : bar).map(e => ({ ...e }))
}

/** `/comments` affiche la Boîte : son entrée est celle de la Boîte. */
const SAME_ENTRY: Partial<Record<string, TabName>> = { comments: 'inbox' }

const ongletOf = (href: string): string | undefined => /[?&]onglet=([^&#]*)/.exec(href)?.[1]

/** Adresse de l'entrée active pour la route affichée : les rubriques de Clip, même route, se distinguent par
 *  `?onglet=` (absent ou inconnu : la première). null sur une route hors de la barre (Bibliothèque). */
export function activeHref(bar: readonly BarEntry[], name: string, params?: object | null): string | null {
  const same = bar.filter(e => e.name === (SAME_ENTRY[name] ?? name))
  if (!same.length) return null
  const onglet = (params as { onglet?: unknown } | null | undefined)?.onglet
  return (same.find(e => ongletOf(e.href) === onglet) ?? same[0]).href
}

/** Onglets du groupe (tabs) qu'une adresse peut ouvrir : ceux des barres des apps disponibles, la Boîte par
 *  `/comments`, Planning (route d'arrivée) et la Bibliothèque. Les autres sont masqués par `href: null`, et
 *  expo-router renvoie alors leur adresse à Planning ; l'app ouverte ne masque rien, la barre ne montre que la
 *  sienne. */
export function reachableTabs(apps: readonly AppId[], opts: { assistant: boolean; comments: boolean }): TabName[] {
  const names = new Set<TabName>(['index', 'library'])
  for (const id of apps) if (id !== 'chain') for (const e of appBar(id, opts)) names.add(e.name)
  if (names.has('inbox')) names.add('comments')
  return [...names]
}

/** Où s'ouvre une app de cm dans l'app mobile : un onglet de la maison, un écran, ou sa page du site. */
export type AppTarget = { tab: string } | { screen: string } | { site: string }

/** Content, Community et Clip sont des onglets ; Community s'ouvre sur la Boîte. */
export function appTarget(id: AppId, _apps?: Partial<AppsConfig> | null): AppTarget {
  const home = APPS[id].appHome
  if ('site' in home) return { site: home.site }
  if (id === 'community') return { tab: '/inbox' }
  if (APPS[id].maison || id === 'clip') return { tab: home.route }
  return { screen: home.route }
}

/** Ce que l'app ouvre au lancement : le portail, une autre app que la maison, ou rien (la maison reste). */
export function openingTarget(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): AppTarget | null {
  if (showPortal(prefs, apps)) return { screen: '/portal' }
  const id = openingApp(prefs, apps, 'app')
  return id === homeApp(apps) ? null : appTarget(id, apps)
}

/** Route d'arrivée d'un lancement normal : l'onglet Planning, ou la Boîte en Community seul. `/comments` n'en est
 *  pas une : on n'y arrive que par un lien. */
export function launchHome(segments: readonly string[]): boolean {
  const [a, b] = segments
  return a === '(tabs)' && (b == null || b === 'index' || b === 'inbox')
}

/** Routes traversées au lancement sans suivre de lien : route pas encore connue, connexion. */
export const launchNeutral = (segments: readonly string[]): boolean =>
  segments.length === 0 || segments[0] === 'login' || segments[0] === 'auth'
