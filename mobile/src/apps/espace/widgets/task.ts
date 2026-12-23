// Tâche de fond des widgets, définie au chargement du point d'entrée (mobile/index.ts) : le système la lance aussi app
// fermée (Android WorkManager), sans qu'aucun écran ne soit monté.
import * as BackgroundTask from 'expo-background-task'
import * as TaskManager from 'expo-task-manager'
import { refreshInBackground, widgetsAvailable } from './sync'

const TASK = 'cm-widgets-refresh'
const MINUTES = 30

if (widgetsAvailable()) {
  TaskManager.defineTask(TASK, async () => {
    const ok = await refreshInBackground().catch(() => false)
    return ok ? BackgroundTask.BackgroundTaskResult.Success : BackgroundTask.BackgroundTaskResult.Failed
  })
}

/** Inscrit la tâche une fois ; rien si le système refuse les tâches de fond à l'app (iPhone : actualisation en
 *  arrière-plan coupée). Android : 30 min au moins entre deux passages, au choix du système. */
export async function scheduleWidgetRefresh(): Promise<void> {
  if (!widgetsAvailable()) return
  if (await BackgroundTask.getStatusAsync() !== BackgroundTask.BackgroundTaskStatus.Available) return
  if (!(await TaskManager.isTaskRegisteredAsync(TASK))) await BackgroundTask.registerTaskAsync(TASK, { minimumInterval: MINUTES })
}

export async function unscheduleWidgetRefresh(): Promise<void> {
  if (!widgetsAvailable()) return
  if (await TaskManager.isTaskRegisteredAsync(TASK)) await BackgroundTask.unregisterTaskAsync(TASK)
}
