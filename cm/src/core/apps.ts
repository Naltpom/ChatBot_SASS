// FICHIER COPIÉ depuis shared/cm-core/apps.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Apps de cm réunies par le lanceur (docs/ARCHITECTURE.md) : registre, préférences d'ouverture et règles du lanceur,
// communes au site (cm/) et à l'app (mobile/).
// Content et Community forment la maison ; chaque app disponible compte pour une : Content et Community en font deux.
// Sans `apps` dans /api/cm/config : la maison seule, sans lanceur. Sans aucune app de la maison : la maison complète,
// jamais une barre vide.

export type AppId = 'content' | 'community' | 'clip' | 'chain'
export type AppIcon = 'calendar' | 'comment' | 'video' | 'bolt'
/** Accueil dans l'app mobile : une route de l'app, ou une page du site ouverte connectée. */
export type AppHome = { route: string } | { site: string }

export interface AppDef {
  id: AppId
  name: string
  color: string
  icon: AppIcon
  siteHome: string
  appHome: AppHome
  featureKey: string
  kind: 'app'
  maison: boolean
  access: 'members' | 'invited' | 'cm_admins'
}

export const APP_IDS: readonly AppId[] = ['content', 'community', 'clip', 'chain']

export const APPS: Readonly<Record<AppId, AppDef>> = {
  content: {
    id: 'content', name: 'Content Manager', color: '#c93f17', icon: 'calendar', siteHome: '/planning',
    appHome: { route: '/' }, featureKey: 'app_content', kind: 'app', maison: true, access: 'members',
  },
  community: {
    id: 'community', name: 'Community Manager', color: '#1d4ed8', icon: 'comment', siteHome: '/commentaires',
    appHome: { route: '/inbox' }, featureKey: 'app_community', kind: 'app', maison: true, access: 'members',
  },
  clip: {
    id: 'clip', name: 'Clip Maker', color: '#7e22ce', icon: 'video', siteHome: '/clip-maker',
    appHome: { route: '/clip' }, featureKey: 'app_clip', kind: 'app', maison: false, access: 'invited',
  },
  chain: {
    id: 'chain', name: 'Chain Maker', color: '#047857', icon: 'bolt', siteHome: '/chain',
    appHome: { route: '/chain' }, featureKey: 'app_chain', kind: 'app', maison: false, access: 'cm_admins',
  },
}

/** Champ `apps` de GET /api/cm/config. */
export type AppsConfig = Record<AppId, boolean>
export type Runtime = 'site' | 'app'

/** Préférences d'ouverture (GET/PATCH /api/cm/profile/apps) : `open` = dernière app, portail à chaque ouverture, ou
 *  une app épinglée ; `seen` = apps déjà présentées par le portail ; `portal_new` = portail pour une app nouvelle. */
export type AppsOpen = 'last' | 'portal' | AppId
export interface AppsPrefs {
  open: AppsOpen
  last: AppId | null
  seen: AppId[]
  portal_new: boolean
}

export const DEFAULT_APPS_PREFS: Readonly<AppsPrefs> = { open: 'last', last: null, seen: [], portal_new: true }

const isAppId = (v: unknown): v is AppId => typeof v === 'string' && (APP_IDS as readonly string[]).includes(v)

/** Préférences lues de l'API ; toute valeur illisible prend sa valeur par défaut. */
export function launcherPrefs(raw: unknown): AppsPrefs {
  const r = (raw && typeof raw === 'object' ? raw : {}) as Record<string, unknown>
  const open = r.open === 'last' || r.open === 'portal' || isAppId(r.open) ? r.open : DEFAULT_APPS_PREFS.open
  const seen = Array.isArray(r.seen) ? APP_IDS.filter(id => (r.seen as unknown[]).includes(id)) : []
  return {
    open,
    last: isAppId(r.last) ? r.last : null,
    seen,
    portal_new: typeof r.portal_new === 'boolean' ? r.portal_new : DEFAULT_APPS_PREFS.portal_new,
  }
}

export type HomeMode = 'both' | 'content' | 'community'

/** Apps de la maison disponibles : une seule si l'autre est retirée ; les deux retirées, la maison complète, jamais
 *  une maison vide. */
export function homeMode(apps?: Partial<AppsConfig> | null): HomeMode {
  const content = apps?.content === true
  const community = apps?.community === true
  if (content && !community) return 'content'
  if (community && !content) return 'community'
  return 'both'
}

/** App de la maison ouverte par défaut. */
export const homeApp = (apps?: Partial<AppsConfig> | null): AppId =>
  homeMode(apps) === 'community' ? 'community' : 'content'

/** Apps disponibles, dans l'ordre du lanceur. */
export function launcherApps(apps?: Partial<AppsConfig> | null): AppId[] {
  const mode = homeMode(apps)
  const home: AppId[] = mode === 'both' ? ['content', 'community'] : [mode]
  return [...home, ...APP_IDS.filter(id => !APPS[id].maison && apps?.[id] === true)]
}

export const launcherHas = (apps: Partial<AppsConfig> | null | undefined, id: AppId): boolean =>
  launcherApps(apps).includes(id)

const declaresApps = (apps?: Partial<AppsConfig> | null): boolean =>
  !!apps && APP_IDS.some(id => typeof apps[id] === 'boolean')

/** Nombre d'apps du lanceur : chaque app disponible ; sans `apps` déclaré, 1 (la maison seule). */
export const homeCount = (apps?: Partial<AppsConfig> | null): number =>
  declaresApps(apps) ? launcherApps(apps).length : 1

export const showLauncher = (apps?: Partial<AppsConfig> | null): boolean => homeCount(apps) >= 2

const PATHS: Record<Runtime, [string, AppId][]> = {
  site: [['/commentaires', 'community'], [APPS.clip.siteHome, 'clip'], ['/chain', 'chain'], ['/planning', 'content'],
    ['/brouillons', 'content'], ['/a-valider', 'content'], ['/stats', 'content'], ['/videos', 'content'],
    ['/nouvelle', 'content'], ['/brouillon', 'content']],
  app: [['/comments', 'community'], ['/inbox', 'community'], ['/messages', 'community'], ['/keyword', 'community'],
    ['/chain', 'chain'], ['/clip', 'clip'], ['/', 'content'], ['/index', 'content'], ['/stats', 'content'],
    ['/publish', 'content'], ['/drafts', 'content']],
}

/** App à qui appartient une adresse du site ou une route de l'app (préfixe par segment entier, requête et ancre
 *  ignorées), sans regarder si elle est disponible ; null pour une page partagée (Bibliothèque, Réglages…). */
export function pathApp(path: string, runtime: Runtime = 'site'): AppId | null {
  const p = path.split(/[?#]/)[0].replace(/\/+$/, '') || '/'
  return PATHS[runtime].find(([prefix]) => p === prefix || (prefix !== '/' && p.startsWith(`${prefix}/`)))?.[1] ?? null
}

/** App ouverte d'après l'adresse du site ou la route de l'app. Une page partagée (Assistant, Bibliothèque, Réglages…)
 *  ou d'une app indisponible garde `fallback`, l'app d'où l'on vient, s'il est disponible ; sinon l'app de la maison
 *  ouverte par défaut. */
export function launcherCurrentApp(
  path: string, apps?: Partial<AppsConfig> | null, runtime: Runtime = 'site', fallback?: AppId | null,
): AppId {
  const hit = pathApp(path, runtime)
  if (hit && launcherHas(apps, hit)) return hit
  return fallback && launcherHas(apps, fallback) ? fallback : homeApp(apps)
}

/** App à ouvrir au lancement : app épinglée, sinon dernière app choisie, sinon la maison. Une app indisponible, ou
 *  une app dont l'accueil mobile est une page du site, ouvre la maison. */
export function openingApp(prefs: AppsPrefs, apps: Partial<AppsConfig> | null | undefined, runtime: Runtime): AppId {
  const home = homeApp(apps)
  if (!showLauncher(apps)) return home
  const target = isAppId(prefs.open) ? prefs.open : prefs.last
  if (!target || !launcherHas(apps, target)) return home
  if (runtime === 'app' && 'site' in APPS[target].appHome) return home
  return target
}

/** Apps marquées « Nouveau » dans le portail : disponibles et pas encore vues. Aucune à la première présentation. */
export function launcherNewApps(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): AppId[] {
  if (prefs.seen.length === 0) return []
  return launcherApps(apps).filter(id => !prefs.seen.includes(id))
}

/** Portail à l'ouverture : jamais avec une seule app ; sinon la première fois, à chaque ouverture si demandé, ou
 *  pour une app nouvelle si `portal_new`. */
export function showPortal(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): boolean {
  if (!showLauncher(apps)) return false
  if (prefs.open === 'portal' || prefs.seen.length === 0) return true
  return prefs.portal_new && launcherNewApps(prefs, apps).length > 0
}

/** `seen` à enregistrer après le portail : les apps disponibles seulement, pour qu'une app retirée puis rendue
 *  revienne en « Nouveau ». */
export const launcherSeenAfterPortal = (apps?: Partial<AppsConfig> | null): AppId[] => launcherApps(apps)

const hasAllApps = (apps?: Partial<AppsConfig> | null): apps is AppsConfig =>
  !!apps && APP_IDS.every(id => typeof apps[id] === 'boolean')

/** `seen` nettoyé quand une app hors maison déjà vue n'est plus disponible (`seen` ∩ apps disponibles), sinon null.
 *  Sans `apps` complet (réponse de /config sans ce champ), null : on n'efface rien. */
export function launcherPrunedSeen(prefs: AppsPrefs, apps?: Partial<AppsConfig> | null): AppId[] | null {
  if (!hasAllApps(apps)) return null
  const available = launcherApps(apps)
  if (!prefs.seen.some(id => !APPS[id].maison && !available.includes(id))) return null
  return prefs.seen.filter(id => available.includes(id))
}

/** Relecture unique de /profile/apps pour nettoyer `seen` : seulement si le lanceur était affiché à la session
 *  précédente (nombre d'apps gardé sur l'appareil) et ne l'est plus. Avec le lanceur affiché, les préférences sont
 *  déjà lues et `launcherPrunedSeen` s'applique sans requête de plus. */
export const launcherRecheckSeen = (previousCount: number | null | undefined, apps?: Partial<AppsConfig> | null)
  : boolean => hasAllApps(apps) && (previousCount ?? 0) >= 2 && !showLauncher(apps)
