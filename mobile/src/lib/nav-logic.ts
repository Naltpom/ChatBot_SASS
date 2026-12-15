// Règles de l'en-tête et de la barre du bas, sans React (testées : nav-logic.test.ts ; mêmes règles que cm/src/shell/nav.ts
// et cm/src/shell/home-nav.ts).
import {
  APPS, homeApp, launcherCurrentApp, launcherHas, openingApp, showPortal, type AppId, type AppsConfig, type AppsPrefs,
} from '../core/socle/apps.ts'

/** Ce qui attend, par ligne de la feuille « Moi » ; `news` : nouveautés de « Quoi de neuf » pas encore vues. */
export interface Waiting { invitations: number; reconnect: number; news: number }
export type Badge = { kind: 'count'; n: number } | { kind: 'dot' } | null

/** Pastille de l'avatar : un point quand une nouveauté de « Quoi de neuf » n'est pas lue. Invitations et comptes à
 *  reconnecter sont dans la cloche et sur leur ligne de la feuille « Moi » ; les vidéos à valider sur l'onglet
 *  Brouillons. */
export function avatarBadge(w: Waiting): Badge {
  return (w.news ?? 0) > 0 ? { kind: 'dot' } : null
}

/** Lignes de la feuille « Moi » qui peuvent attendre quelque chose. */
export type MeWait = keyof Waiting

/** Ce que la pastille couvre (libellé accessible de l'avatar). */
export const BADGE_KEYS: readonly MeWait[] = ['news']

/** Icônes de la feuille « Moi », toutes présentes dans `IconName` (ui/icons.ts). */
export type MeIcon = 'users' | 'share' | 'folder' | 'settings' | 'star' | 'info'

/** Une ligne de la feuille « Moi » : adresse, libellé français (clé de traduction), icône, ce qu'elle attend. */
export interface MeItem { to: string; label: string; icon: MeIcon; wait?: MeWait; hint?: string }

/** Feuille « Moi » : pages hors des barres d'app, mêmes libellés que le site. La Bibliothèque n'est dans aucune
 *  barre, même sans Assistant : elle est ici dès que Content est disponible et que le tiroir a un Google Drive
 *  (`drive` : core/socle/storage.ts, driveVisible). */
export const meItems = (content: boolean, whatsNew: boolean, drive = true): MeItem[] => [
  { to: '/accounts', label: 'Mes réseaux', icon: 'users', wait: 'reconnect' },
  { to: '/people', label: 'Partage', icon: 'share', wait: 'invitations' },
  ...(content && drive ? [{ to: '/library', label: 'Bibliothèque', icon: 'folder' as const }] : []),
  { to: '/settings', label: 'Réglages', icon: 'settings' },
  ...(whatsNew ? [{ to: '/whats-new', label: 'Quoi de neuf', icon: 'star' as const, wait: 'news' as const }] : []),
  { to: '/settings/help', label: 'Aide et avis', icon: 'info' },
]

/** Phrase à traduire : clé française et ses variables (`t(key, vars)`). */
export interface Phrase { key: string; vars: Record<string, string | number> }

/** Libellé accessible d'une entrée de la barre avec sa pastille ; null sans pastille (le libellé seul). La pastille de
 *  Brouillons additionne brouillons et propositions du Drive : « en attente » couvre les deux. */
export function tabA11y(onglet: string, badge: BarEntry['badge'], n: number): Phrase | null {
  if (!badge || n <= 0) return null
  if (badge === 'drafts') return { key: '{onglet}, {n} en attente', vars: { onglet, n } }
  return n === 1 ? { key: '{onglet}, 1 non lu', vars: { onglet } } : { key: '{onglet}, {n} non lus', vars: { onglet, n } }
}

/** Libellé accessible de la tuile du lanceur ; `dot` : le point des non lus de Community y est affiché. */
export function launcherTileA11y(app: string, community: string, unread: number, dot: boolean): Phrase {
  if (!dot || unread <= 0) return { key: '{app}. Changer d’app', vars: { app } }
  return unread === 1 ? { key: '{app}. Changer d’app. 1 non lu dans {community}', vars: { app, community } }
    : { key: '{app}. Changer d’app. {n} non lus dans {community}', vars: { app, community, n: unread } }
}

/** Libellé accessible d'une ligne de « Tes apps » : nom, usage et non lus de la ligne. */
export function launcherRowA11y(app: string, usage: string, n: number): Phrase {
  if (n <= 0) return { key: '{app}. {usage}', vars: { app, usage } }
  return n === 1 ? { key: '{app}. {usage}. 1 non lu', vars: { app, usage } } : { key: '{app}. {usage}. {n} non lus', vars: { app, usage, n } }
}

/** Écrans où le Drive compte (Planning, Bibliothèque, Nouvelle publication, Brouillons, Comptes) : seuls à ouvrir
 *  l'écran « Connecter votre Google Drive ». Ailleurs (Réglages, Aide, Partage…), rien. Même règle que le site
 *  (cm/src/shell/nav.ts, `driveMatters`). `segments` : ceux d'expo-router. */
export function drivePromptHere(segments: readonly string[]): boolean {
  const [a, b] = segments
  if (a === '(tabs)') return b == null || b === 'index' || b === 'library' || b === 'drafts'
  return a === 'new' || a === 'accounts'
}

/** Onglets où la puce « Afficher : … » apparaît sous le titre (les autres pages montrent tout). */
export const SCOPED_TABS = ['index', 'stats', 'drafts', 'comments', 'inbox', 'messages', 'keyword'] as const

/** Routes du groupe (tabs) : un fichier chacune dans app/(tabs)/. */
export const TAB_NAMES = ['index', 'stats', 'publish', 'drafts', 'clip', 'chain', 'inbox', 'comments', 'keyword', 'messages',
  'assistant', 'library'] as const
export type TabName = typeof TAB_NAMES[number]

/** Titre de chaque onglet, le même que dans app/(tabs)/_layout.tsx : clé française, nom propre pour Clip et Chain. */
export const TAB_TITLES: Record<TabName, string> = {
  index: 'Planning', stats: 'Stats', publish: 'Planifier', drafts: 'Brouillons', clip: APPS.clip.name, chain: APPS.chain.name,
  inbox: 'Boîte', comments: 'Boîte', keyword: 'Mots‑clés', messages: 'Messages', assistant: 'Assistant', library: 'Bibliothèque',
}

/** Libellé de la flèche d'un écran posé sur les onglets : le titre de l'onglet affiché dessous. Sans lui, la flèche
 *  porterait le nom de route du groupe, « (tabs) ». « Retour » tant que le groupe n'a pas d'onglet affiché. */
export function tabBackTitle(name: string | undefined): string {
  return name && (TAB_NAMES as readonly string[]).includes(name) ? TAB_TITLES[name as TabName] : 'Retour'
}

/** Icônes de la barre, toutes présentes dans `IconName` (ui/icons.ts). */
export type BarIcon = 'calendar' | 'chart' | 'plus' | 'clock' | 'star' | 'comment' | 'search' | 'users' | 'video' | 'grid'
  | 'settings' | 'bolt'

/** Une entrée de la barre du bas : route du groupe (tabs), adresse ouverte, libellé français (clé de traduction),
 *  icône et pastille (`drafts` : vidéos à valider, `unread` : commentaires non lus). */
export interface BarEntry { name: TabName; href: string; label: string; icon: BarIcon; badge: 'drafts' | 'unread' | null }

const ASSISTANT: BarEntry = { name: 'assistant', href: '/assistant', label: 'Assistant', icon: 'star', badge: null }

const BARS: Record<AppId, BarEntry[]> = {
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
  chain: [
    { name: 'chain', href: '/chain', label: 'Automatisations', icon: 'bolt', badge: null },
  ],
}

/** Barre du bas de l'app ouverte, Assistant en dernier s'il est disponible (jamais la Bibliothèque à sa place).
 *  Community sans les commentaires dans l'app : la barre de Content. Clip : Réglages pour un admin de CM seulement
 *  (`clipAdmin`). */
export function appBar(app: AppId, opts: { assistant: boolean; comments: boolean; clipAdmin?: boolean }): BarEntry[] {
  const clip = opts.clipAdmin ? BARS.clip : BARS.clip.filter(e => ongletOf(e.href) !== 'reglages')
  const bar = app === 'clip' ? clip : app === 'community' && !opts.comments ? BARS.content : BARS[app]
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
  for (const id of apps) for (const e of appBar(id, opts)) names.add(e.name)
  if (names.has('inbox')) names.add('comments')
  return [...names]
}

/** Où s'ouvre une app de cm dans l'app mobile : un onglet du groupe (tabs), ou sa page du site. */
export type AppTarget = { tab: string } | { site: string }

export function appTarget(id: AppId): AppTarget {
  const home = APPS[id].appHome
  return 'site' in home ? { site: home.site } : { tab: home.route }
}

/** Ce que l'app ouvre au lancement : le portail (écran posé), une autre app que la maison, ou rien (la maison reste). */
export function openingTarget(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): AppTarget | { screen: string } | null {
  if (showPortal(prefs, apps)) return { screen: '/portal' }
  const id = openingApp(prefs, apps, 'app')
  return id === homeApp(apps) ? null : appTarget(id)
}

/** Apps ouvertes en onglet, seules à devenir l'app ouverte : une app dont l'accueil est une page du site n'en est
 *  jamais une. */
export const opensInTab = (id: AppId): boolean => 'tab' in appTarget(id)

/** App dont la barre s'affiche sur la route `route` du groupe (tabs), et si elle devient l'app ouverte. Tant que
 *  /config n'a pas répondu (ou s'il échoue), la barre suit les apps de la maison et n'est pas retenue : un lien vers
 *  Clip montrerait la barre de Content, Clip étant encore inconnu. */
export function barApp(route: string, config: { apps?: Partial<AppsConfig> | null } | null | undefined, opened: AppId | null):
  { app: AppId; remember: boolean } {
  return { app: launcherCurrentApp(`/${route}`, config?.apps, 'app', opened), remember: !!config }
}

/** App ouverte gardée quand la personne connectée change : celle de la personne précédente ne sert pas de repli à la
 *  suivante. */
export const openedForUser = (opened: AppId | null, previousUser: number | null, user: number | null): AppId | null =>
  previousUser === user ? opened : null

/** Point sur la tuile du lanceur : des non lus, et l'app ouverte n'est pas Community, où la pastille de la Boîte
 *  les montre déjà. */
export const launcherDot = (unread: number, current: AppId, apps: Partial<AppsConfig> | null | undefined): boolean =>
  unread > 0 && current !== 'community' && launcherHas(apps, 'community')

const TAB_PATHS = new Set(['/', ...TAB_NAMES.map(n => `/${n}`)])

/** Vrai pour l'adresse d'un onglet du groupe (tabs) (`/inbox`, `/clip?onglet=projets`…) ; `/clip/<id>` est un écran. */
export function isTabHref(href: string): boolean {
  return TAB_PATHS.has(href.split(/[?#]/)[0].replace(/(.)\/+$/, '$1'))
}

/** Comment ouvrir une adresse sans créer un deuxième groupe d'onglets : depuis les onglets, `navigate` ; depuis un
 *  écran posé dessus, `dismissTo`, qui revient au groupe existant (dans expo-router, `navigate` y empilerait un
 *  nouveau groupe, et `dismissTo` lancé depuis les onglets est ignoré par leur navigateur). Un écran s'empile. */
export function hrefMove(href: string, inTabs: boolean): 'navigate' | 'dismissTo' | 'push' {
  if (!isTabHref(href)) return 'push'
  return inTabs ? 'navigate' : 'dismissTo'
}

/** Ouverture d'une notification : comme `hrefMove`, sauf sur le compositeur (Nouvelle publication), qui ne se ferme
 *  pas pendant un envoi : tout s'y empile. `segments` : ceux d'expo-router. */
export function notifMove(href: string, segments: readonly string[]): 'navigate' | 'dismissTo' | 'push' {
  return segments[0] === 'new' ? 'push' : hrefMove(href, segments[0] === '(tabs)')
}

/** Ce que `openHref` utilise du routeur d'expo-router. */
interface HrefRouter { navigate(href: never): void; dismissTo(href: never): void; push(href: never): void }

/** Ouvre une adresse de l'app selon `hrefMove`. */
export function openHref(router: HrefRouter, href: string, inTabs: boolean) {
  router[hrefMove(href, inTabs)](href as never)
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

/** Ce que `tabUnder` et `hasScreenBelow` lisent de l'état d'une pile d'expo-router (`useNavigationState`). */
export interface NavStack {
  index: number
  routes: { key?: string; name: string; state?: { index?: number; routes: { name: string; params?: object }[] } }[]
}

/** Écran juste sous l'écran de clé `key`. L'écran affiché n'est pas toujours celui du haut (un éditeur posé sur la
 *  fiche), d'où la recherche par clé ; une clé absente de la pile compte comme un écran posé sur celui du haut. */
function routeBelow(stack: NavStack | undefined, key: string): NavStack['routes'][number] | undefined {
  if (!stack) return undefined
  const pos = stack.routes.findIndex(r => r.key === key)
  return stack.routes[pos < 0 ? stack.index : pos - 1]
}

/** Vrai quand un écran est sous celui de clé `key` : la flèche native y revient. Faux pour un écran seul dans la pile
 *  (lien ouvert à froid), où seul un `replace` vers l'onglet ne crée pas de deuxième groupe d'onglets. Lu dans l'état
 *  de la pile plutôt que par `router.canGoBack()`, qui ne refait pas le rendu quand la pile change. */
export const hasScreenBelow = (stack: NavStack | undefined, key: string): boolean => routeBelow(stack, key) != null

/** Onglet du groupe (tabs) juste sous l'écran de clé `key` (nom et paramètres ; nom absent tant que le groupe n'a pas
 *  d'état) ; undefined quand l'écran dessous n'est pas le groupe d'onglets ou qu'il n'y a pas d'écran dessous. Sert au
 *  libellé de la flèche d'un écran posé, qui porterait sinon le nom de route du groupe, « (tabs) ». */
export function tabUnder(stack: NavStack | undefined, key: string): { name?: string; params?: object } | undefined {
  const below = routeBelow(stack, key)
  if (below?.name !== '(tabs)') return undefined
  const tab = below.state?.routes[below.state.index ?? 0]
  return { name: tab?.name, params: tab?.params }
}
