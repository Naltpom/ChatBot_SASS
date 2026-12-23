// Garde les widgets à jour pendant que l'app tourne : à la connexion, au passage en arrière-plan (chiffres frais
// pour l'écran d'accueil) ; à la déconnexion, plus rien de la personne sur l'écran d'accueil.
import { useEffect } from 'react'
import { AppState } from 'react-native'
import { useSession } from '../../../lib/session'
import { clearWidgets, refreshWidgets, widgetsAvailable } from './sync'
import { scheduleWidgetRefresh, unscheduleWidgetRefresh } from './task'

export function WidgetsSync() {
  const { me, ready } = useSession()
  const id = me?.id ?? null
  useEffect(() => {
    if (!widgetsAvailable() || !ready) return
    if (id === null) {
      clearWidgets().catch(() => {})
      unscheduleWidgetRefresh().catch(() => {})
      return
    }
    refreshWidgets().catch(() => {})
    scheduleWidgetRefresh().catch(() => {})
    const sub = AppState.addEventListener('change', s => { if (s === 'background') refreshWidgets().catch(() => {}) })
    return () => sub.remove()
  }, [id, ready])
  return null
}
