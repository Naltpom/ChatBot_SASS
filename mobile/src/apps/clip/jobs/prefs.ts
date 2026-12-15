// Choix de Clip Maker gardés sur le téléphone (source de « Nouveau », filtres de recherche, dernière liste, zones des
// applis, série, programmation automatique).
import AsyncStorage from '@react-native-async-storage/async-storage'
import type { NEW_SOURCE_KEY } from '../../../core/apps/clip/jobs/clip-home.ts'

export type PrefKey = typeof NEW_SOURCE_KEY | 'clip.filters' | 'clip.current' | 'clip.safe' | 'clip.series' | 'clip.auto'

/** Valeur relue ; `parse` reçoit null si rien n'est gardé ou si la lecture échoue. */
export async function loadPref<T>(key: PrefKey, parse: (raw: string | null) => T): Promise<T> {
  let raw: string | null = null
  try { raw = await AsyncStorage.getItem(key) } catch { /* stockage indisponible : valeurs par défaut */ }
  return parse(raw)
}

export const savePref = (key: PrefKey, value: unknown): Promise<void> => savePrefText(key, JSON.stringify(value))

/** Valeur déjà mise en texte (ex. `storedAutoPrefs`). */
export async function savePrefText(key: PrefKey, text: string): Promise<void> {
  try { await AsyncStorage.setItem(key, text) } catch { /* choix perdu, sans gêner l'écran */ }
}
