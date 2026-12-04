// Choix de Clip Maker gardés sur le téléphone (filtres de recherche, dernière liste, zones des applis, série).
import AsyncStorage from '@react-native-async-storage/async-storage'

export type PrefKey = 'clip.filters' | 'clip.current' | 'clip.safe' | 'clip.series'

/** Valeur relue ; `parse` reçoit null si rien n'est gardé ou si la lecture échoue. */
export async function loadPref<T>(key: PrefKey, parse: (raw: string | null) => T): Promise<T> {
  let raw: string | null = null
  try { raw = await AsyncStorage.getItem(key) } catch { /* stockage indisponible : valeurs par défaut */ }
  return parse(raw)
}

export async function savePref(key: PrefKey, value: unknown): Promise<void> {
  try { await AsyncStorage.setItem(key, JSON.stringify(value)) } catch { /* choix perdu, sans gêner l'écran */ }
}
