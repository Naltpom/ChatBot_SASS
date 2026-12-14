// Préférences d'ouverture des apps (GET / PATCH /api/cm/profile/apps), communes au site et à l'app, ouverture de
// l'app au lancement et app ouverte. Préférences lues seulement quand le lanceur est affiché (au moins deux apps) ;
// le téléphone en garde une copie pour décider sans attendre le réseau.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { useRouter } from 'expo-router'
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'
import { getAppsPrefs, patchAppsPrefs } from '../../lib/api'
import { useSession } from '../../lib/session'
import { t } from '../../lib/i18n'
import { launchHome, launchNeutral, openedForUser, openingTarget, opensInTab } from '../../lib/nav-logic'
import {
  APP_IDS, APPS, homeCount, launcherPrefs, launcherPrunedSeen, launcherRecheckSeen, showLauncher, type AppId, type AppsConfig,
  type AppsPrefs,
} from '../../core/socle/apps.ts'

/** Délai au-delà duquel l'ouverture se décide avec la copie du téléphone plutôt que la réponse de l'API. */
const OPENING_WAIT_MS = 2000

const prefsKey = (user: number) => `cm.apps-prefs.${user}`
const countKey = (user: number) => `cm.apps-count.${user}`

interface Store { user: number | null; prefs: AppsPrefs | null; fresh: boolean }
let store: Store = { user: null, prefs: null, fresh: false }
const listeners = new Set<() => void>()
const emit = (next: Store) => { store = next; listeners.forEach(l => l()) }
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }
let syncedFor: string | null = null

const complete = (apps?: Partial<AppsConfig> | null): apps is AppsConfig =>
  !!apps && APP_IDS.every(id => typeof apps[id] === 'boolean')

function keep(user: number, prefs: AppsPrefs, show = true) {
  AsyncStorage.setItem(prefsKey(user), JSON.stringify(prefs)).catch(() => {})
  if (show && store.user === user) emit({ user, prefs, fresh: true })
}

async function sync(user: number, apps: AppsConfig | undefined) {
  const shown = showLauncher(apps)
  const previous = Number(await AsyncStorage.getItem(countKey(user)).catch(() => null)) || null
  if (complete(apps)) AsyncStorage.setItem(countKey(user), String(homeCount(apps))).catch(() => {})
  if (!shown && !launcherRecheckSeen(previous, apps)) return
  if (shown && !store.prefs) {
    const raw = await AsyncStorage.getItem(prefsKey(user)).catch(() => null)
    try { if (raw && store.user === user && !store.prefs) emit({ user, prefs: launcherPrefs(JSON.parse(raw)), fresh: false }) } catch { /* copie illisible */ }
  }
  try {
    let prefs = launcherPrefs(await getAppsPrefs())
    // Une app retirée sort de `seen` : rendue plus tard, elle revient en « Nouveau » dans le portail.
    const pruned = launcherPrunedSeen(prefs, apps)
    if (pruned) prefs = launcherPrefs(await patchAppsPrefs({ seen: pruned }))
    keep(user, prefs, shown)
  } catch { /* hors ligne : la copie du téléphone reste */ }
}

/** Préférences d'ouverture de la personne connectée ; `prefs` null tant qu'elles ne sont pas connues. */
export function useAppsPrefs() {
  const { me, config } = useSession()
  const apps = config?.apps
  const enabled = showLauncher(apps)
  const user = me?.id ?? null
  const state = useSyncExternalStore(subscribe, () => store)
  const key = user == null || !config ? null : `${user}:${APP_IDS.map(id => (apps?.[id] ? 1 : 0)).join('')}`
  useEffect(() => {
    const keptOpened = openedForUser(opened, store.user, user)
    if (keptOpened !== opened) setOpened(keptOpened)
    if (store.user !== user) { emit({ user, prefs: null, fresh: false }); syncedFor = null }
    if (key == null || user == null || syncedFor === key) return
    syncedFor = key
    sync(user, apps)
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps -- user et apps résumés par key : synchronisé une fois par personne et par jeu d'apps actives, pas à chaque objet config neuf

  const save = useCallback(async (patch: Partial<AppsPrefs>) => {
    if (user == null) return
    const before = store
    if (store.prefs && store.user === user) emit({ ...store, prefs: { ...store.prefs, ...patch } })
    try {
      keep(user, launcherPrefs(await patchAppsPrefs(patch)))
    } catch (e) {
      if (store.user === user) emit(before)
      throw e
    }
  }, [user])

  const reload = useCallback(async () => {
    if (user == null || !enabled) return
    keep(user, launcherPrefs(await getAppsPrefs()))
  }, [user, enabled])

  const mine = state.user === user
  return { apps, enabled, prefs: mine ? state.prefs : null, fresh: mine && state.fresh, save, reload }
}

/** Libellé du choix d'ouverture (Réglages › Apps). */
export function openLabel(prefs: AppsPrefs | null): string | null {
  if (!prefs) return null
  if (prefs.open === 'last') return t('Dernière app utilisée')
  if (prefs.open === 'portal') return t('Choisir à chaque ouverture')
  return APPS[prefs.open].name
}

// Ouverture : décidée une seule fois par lancement, et seulement si l'app est arrivée sur sa route d'accueil sans
// rien suivre d'autre (notification touchée, vidéo partagée, invitation, inscription, liste d'attente…).
type Launch = 'waiting' | 'settled' | 'done'
let launch: Launch = 'waiting'
const launchListeners = new Set<() => void>()
const setLaunch = (next: Launch) => { launch = next; launchListeners.forEach(l => l()) }
const subscribeLaunch = (l: () => void) => { launchListeners.add(l); return () => { launchListeners.delete(l) } }

/** Suivi des routes du lancement, appelé par la racine ; `settled` : la porte d'entrée laisse entrer dans l'app. */
export function useLaunchWatch(segments: readonly string[], settled: boolean) {
  const path = segments.join('/')
  useEffect(() => {
    if (launch === 'done') return
    if (!launchHome(segments)) { if (!launchNeutral(segments)) setLaunch('done'); return }
    if (settled && launch === 'waiting') setLaunch('settled')
  }, [path, settled]) // eslint-disable-line react-hooks/exhaustive-deps -- segments comparé par son chemin joint : un tableau neuf pour la même route ne relance pas
}

/** Ouverture de l'app (onglet d'accueil) : portail, ou l'app choisie à l'ouverture. */
export function useAppsOpening() {
  const router = useRouter()
  const { apps, enabled, prefs, fresh } = useAppsPrefs()
  const state = useSyncExternalStore(subscribeLaunch, () => launch)
  const [waited, setWaited] = useState(false)
  useEffect(() => {
    if (state !== 'settled') return
    const tm = setTimeout(() => setWaited(true), OPENING_WAIT_MS)
    return () => clearTimeout(tm)
  }, [state])
  useEffect(() => {
    if (state !== 'settled') return
    if (!enabled) { setLaunch('done'); return }
    if (!fresh && !waited) return
    setLaunch('done')
    const target = prefs ? openingTarget(prefs, apps) : null
    if (!target) return
    if ('tab' in target) router.navigate(target.tab as never)
    else if ('screen' in target) router.push(target.screen as never)
  }, [state, enabled, fresh, waited]) // eslint-disable-line react-hooks/exhaustive-deps -- prefs, apps et router lus au moment où l'ouverture se décide : une relecture des préférences ne relance pas la navigation
}

// App ouverte : celle de la dernière route d'une app affichée. L'Assistant, la Bibliothèque et les autres écrans
// partagés gardent sa barre et sa tuile. Seules les apps ouvertes en onglet comptent (`opensInTab`).
let opened: AppId | null = null
const openedListeners = new Set<() => void>()
const subscribeOpened = (l: () => void) => { openedListeners.add(l); return () => { openedListeners.delete(l) } }
const setOpened = (id: AppId | null) => { opened = id; openedListeners.forEach(l => l()) }

export function rememberOpenedApp(id: AppId) {
  if (id !== opened && opensInTab(id)) setOpened(id)
}

/** App ouverte, repli de `launcherCurrentApp` pour les écrans partagés ; null avant la première route d'une app. */
export const useOpenedApp = (): AppId | null => useSyncExternalStore(subscribeOpened, () => opened)
