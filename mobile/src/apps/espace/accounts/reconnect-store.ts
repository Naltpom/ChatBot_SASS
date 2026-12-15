// File de la reconnexion en lot (core/apps/espace/accounts/reconnect.ts), gardée dans AsyncStorage : elle survit aux allers-retours dans
// le navigateur chez la plateforme, même si Android ferme l'app entre-temps.
import AsyncStorage from '@react-native-async-storage/async-storage'
import { parseQueue, RECONNECT_KEY, type ReconnectQueue } from '../../../core/apps/espace/accounts/reconnect.ts'

export async function loadQueue(now = Date.now()): Promise<ReconnectQueue | null> {
  try { return parseQueue(await AsyncStorage.getItem(RECONNECT_KEY), now) } catch { return null }
}

export async function saveQueue(q: ReconnectQueue | null): Promise<void> {
  try {
    if (q) await AsyncStorage.setItem(RECONNECT_KEY, JSON.stringify(q))
    else await AsyncStorage.removeItem(RECONNECT_KEY)
  } catch { /* stockage indisponible : la file s'arrête au prochain retour */ }
}
