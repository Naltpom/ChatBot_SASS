// Actualisation des widgets : lit GET /api/cm/widgets pour les comptes de chaque widget, prépare les textes et les
// envoie au système (updateSnapshot). Appelée à l'ouverture de l'app, au passage en arrière-plan, par l'écran
// Widgets, et par une tâche de fond (Android : WorkManager, au mieux toutes les 30 min ; iOS : quand le système le
// permet, sans garantie de rythme).
import AsyncStorage from '@react-native-async-storage/async-storage'
import * as BackgroundTask from 'expo-background-task'
import * as Linking from 'expo-linking'
import * as TaskManager from 'expo-task-manager'
import { Platform } from 'react-native'
import { call, currentDevice, loadDevice } from '../../../lib/http'
import { locale, t } from '../../../lib/i18n'
import { WIDGETS } from './layouts'
import { INITIAL } from './initial.ts'
import {
  DATA_WIDGETS, WIDGET_NAMES, accountsFor, buildProps, mergeData, parsePrefs, requestsFor,
  type AllProps, type WidgetData, type WidgetName, type WidgetPrefs,
} from './logic.ts'

const PREFS_KEY = 'cm.widgets.prefs'
const TASK = 'cm-widgets-refresh'
const MINUTES = 30

export const widgetsAvailable = () => Platform.OS === 'ios' || Platform.OS === 'android'

export async function loadPrefs(): Promise<WidgetPrefs> {
  return parsePrefs(await AsyncStorage.getItem(PREFS_KEY).catch(() => null))
}

export async function savePrefs(prefs: WidgetPrefs): Promise<void> {
  await AsyncStorage.setItem(PREFS_KEY, JSON.stringify(prefs))
}

function show<K extends WidgetName>(name: K, props: AllProps[K]) {
  try {
    WIDGETS[name]?.updateSnapshot(props)
  } catch {
    // Un widget que le système refuse d'actualiser n'empêche pas les autres de l'être.
  }
}

/** Remet les widgets à leur contenu de départ (déconnexion : plus aucun chiffre ni commentaire sur l'écran d'accueil). */
export function clearWidgets() {
  if (!widgetsAvailable()) return
  for (const name of WIDGET_NAMES) show(name, INITIAL[name])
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

/** Actualise tous les widgets. false : pas connecté, ou lecture impossible (les widgets gardent leur contenu). */
export async function refreshWidgets(): Promise<boolean> {
  if (!widgetsAvailable()) return false
  if (!currentDevice() && !(await loadDevice())) return false
  const prefs = await loadPrefs()
  const reads = new Map<string, Promise<WidgetData | null>>()
  const data: Partial<Record<WidgetName, WidgetData | null>> = {}
  try {
    await Promise.all(DATA_WIDGETS.map(async name => {
      const { key, queries } = requestsFor(accountsFor(prefs, name))
      const read = reads.get(key) ?? fetchFor(queries)
      reads.set(key, read)
      data[name] = await read
    }))
  } catch {
    return false
  }
  const props = buildProps(data, { t, locale: locale(), now: new Date(), link: path => Linking.createURL(path.replace(/^\//, '')) })
  for (const name of WIDGET_NAMES) show(name, props[name])
  return true
}

if (widgetsAvailable()) {
  TaskManager.defineTask(TASK, async () => {
    const ok = await refreshWidgets().catch(() => false)
    return ok ? BackgroundTask.BackgroundTaskResult.Success : BackgroundTask.BackgroundTaskResult.Failed
  })
}

/** Inscrit la tâche de fond une fois ; rien si le système refuse les tâches de fond à l'app (iPhone : actualisation
 *  en arrière-plan coupée). */
export async function scheduleWidgetRefresh(): Promise<void> {
  if (!widgetsAvailable()) return
  if (await BackgroundTask.getStatusAsync() !== BackgroundTask.BackgroundTaskStatus.Available) return
  if (!(await TaskManager.isTaskRegisteredAsync(TASK))) await BackgroundTask.registerTaskAsync(TASK, { minimumInterval: MINUTES })
}

export async function unscheduleWidgetRefresh(): Promise<void> {
  if (!widgetsAvailable()) return
  if (await TaskManager.isTaskRegisteredAsync(TASK)) await BackgroundTask.unregisterTaskAsync(TASK)
}
