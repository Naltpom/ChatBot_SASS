// Actualisation des widgets : lit GET /api/cm/widgets pour les comptes de chaque widget, prépare les textes et les
// envoie au système (updateSnapshot). Appelée à l'ouverture de l'app, au passage en arrière-plan, par l'écran
// Widgets, et par une tâche de fond (Android : WorkManager, au mieux toutes les 30 min ; iOS : quand le système le
// permet, sans garantie de rythme).
import AsyncStorage from '@react-native-async-storage/async-storage'
import * as Linking from 'expo-linking'
import { Platform } from 'react-native'
import { call, currentDevice, loadDevice } from '../../../lib/http'
import { locale, resolve, setLang, t, type LangPref } from '../../../lib/i18n'
import { LANG_KEY } from '../../../ui/theme'
import { WIDGETS } from './layouts'
import { INITIAL } from './initial.ts'
import {
  DATA_WIDGETS, WIDGET_NAMES, accountsFor, buildProps, mergeData, parsePrefs, requestsFor, withoutNulls,
  type AllProps, type WidgetData, type WidgetName, type WidgetPrefs,
} from './logic.ts'

const PREFS_KEY = 'cm.widgets.prefs'
// Change à chaque déconnexion : une actualisation encore en cours à ce moment n'écrit plus rien sur l'écran d'accueil.
let generation = 0

export const widgetsAvailable = () => Platform.OS === 'ios' || Platform.OS === 'android'

export async function loadPrefs(): Promise<WidgetPrefs> {
  return parsePrefs(await AsyncStorage.getItem(PREFS_KEY).catch(() => null))
}

export async function savePrefs(prefs: WidgetPrefs): Promise<void> {
  await AsyncStorage.setItem(PREFS_KEY, JSON.stringify(prefs))
}

function show<K extends WidgetName>(name: K, props: AllProps[K]) {
  try {
    WIDGETS[name]?.updateSnapshot(withoutNulls(props))
  } catch {
    // Un widget que le système refuse d'actualiser n'empêche pas les autres de l'être.
  }
}

/** Déconnexion : widgets remis à leur contenu de départ, choix des comptes oublié (ils sont ceux de la personne). */
export async function clearWidgets() {
  if (!widgetsAvailable()) return
  generation++
  for (const name of WIDGET_NAMES) show(name, INITIAL[name])
  await AsyncStorage.removeItem(PREFS_KEY).catch(() => {})
}

async function fetchFor(queries: { org: number | null; accounts: string | null }[]): Promise<WidgetData | null> {
  const parts = await Promise.all(queries.map(q => {
    const p = new URLSearchParams()
    if (q.org != null) p.set('org_id', String(q.org))
    if (q.accounts) p.set('accounts', q.accounts)
    const s = p.toString()
    return call<WidgetData>(`/api/cm/widgets${s ? `?${s}` : ''}`)
  }))
  return mergeData(parts)
}

/** Comptes choisis tous disparus (déconnectés, retirés du partage) : le widget montre tout mon espace plutôt que rien. */
async function fetchOrAll(queries: { org: number | null; accounts: string | null }[]): Promise<WidgetData | null> {
  const data = await fetchFor(queries)
  if (data && data.accounts.length === 0 && queries.some(q => q.accounts)) return fetchFor([{ org: null, accounts: null }])
  return data
}

/** Actualise tous les widgets. false : pas connecté, ou lecture impossible (les widgets gardent leur contenu). */
export async function refreshWidgets(): Promise<boolean> {
  if (!widgetsAvailable()) return false
  if (!currentDevice() && !(await loadDevice())) return false
  const started = generation
  const prefs = await loadPrefs()
  const reads = new Map<string, Promise<WidgetData | null>>()
  const data: Partial<Record<WidgetName, WidgetData | null>> = {}
  try {
    await Promise.all(DATA_WIDGETS.map(async name => {
      const { key, queries } = requestsFor(accountsFor(prefs, name))
      const read = reads.get(key) ?? fetchOrAll(queries)
      reads.set(key, read)
      data[name] = await read
    }))
  } catch {
    return false
  }
  if (started !== generation || !currentDevice()) return false
  const props = buildProps(data, { t, locale: locale(), now: new Date(), link: path => Linking.createURL(path.replace(/^\//, '')) }, prefs.audienceStats)
  for (const name of WIDGET_NAMES) show(name, props[name])
  return true
}

/** Tâche de fond : sans écran ouvert, rien n'a encore appliqué la langue choisie dans l'app. */
export async function refreshInBackground(): Promise<boolean> {
  setLang(resolve(await AsyncStorage.getItem(LANG_KEY).catch(() => null) as LangPref | null))
  return refreshWidgets()
}
