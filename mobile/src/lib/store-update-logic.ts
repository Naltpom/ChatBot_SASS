// Nouvelle version sur le Play Store / l'App Store, logique pure (testée sans le téléphone). store-update.tsx
// interroge le store et affiche le bandeau ; ici : quand le montrer, quand revérifier, si « Plus tard » est permis.

/** Ce que le store répond (expo-in-app-updates, checkForUpdate) ; seuls les champs utiles ici. */
export interface StoreInfo {
  updateAvailable: boolean
  updateInProgress?: boolean          // Android : mise à jour déjà commencée (app fermée pendant le téléchargement)
  storeVersion?: string | null        // Android : versionCode ; iOS : « 1.0.2 »
  flexibleAllowed?: boolean           // Android : téléchargement en arrière-plan possible
  serverUpdateType?: 'FLEXIBLE' | 'IMMEDIATE' // Android : priorité 4 ou 5 dans la Play Console = IMMEDIATE
}

/** « Plus tard » : cette version n'est plus proposée pendant SNOOZE_MS. */
export interface Snooze { version: string; until: number }

export const SNOOZE_MS = 24 * 3_600_000
/** Au retour dans l'app, on ne redemande pas au store plus d'une fois par heure. */
export const RECHECK_MS = 3_600_000

/** Mise à jour obligatoire (priorité haute dans la Play Console) : pas de « Plus tard ». */
export const isRequired = (info: StoreInfo | null): boolean => !!info?.updateAvailable && info.serverUpdateType === 'IMMEDIATE'

/** Montrer le bandeau ? Une version repoussée revient après 24 h, ou dès qu'une version plus récente sort. */
export function shouldOffer(info: StoreInfo | null, snooze: Snooze | null, now: number): boolean {
  if (!info?.updateAvailable) return false
  if (info.updateInProgress || isRequired(info)) return true
  if (!snooze) return true
  return snooze.version !== (info.storeVersion ?? '') || now >= snooze.until
}

export const snoozeFor = (info: StoreInfo, now: number): Snooze => ({ version: info.storeVersion ?? '', until: now + SNOOZE_MS })

/** Lecture tolérante de la valeur enregistrée (AsyncStorage). */
export function parseSnooze(raw: string | null | undefined): Snooze | null {
  if (!raw) return null
  try {
    const v = JSON.parse(raw) as Partial<Snooze>
    return typeof v.version === 'string' && typeof v.until === 'number' ? { version: v.version, until: v.until } : null
  } catch { return null }
}

/** Revérifier au retour dans l'app ? */
export const dueForCheck = (lastCheck: number, now: number): boolean => now - lastCheck >= RECHECK_MS

/** Page de l'app sur le store, si le téléchargement dans l'app est impossible. */
export function storeUrl(platform: string, androidPackage: string | null | undefined, iosAppId?: string | null): string | null {
  if (platform === 'android' && androidPackage) return `market://details?id=${androidPackage}`
  if (platform === 'ios' && iosAppId) return `itms-apps://apps.apple.com/app/id${iosAppId}`
  return null
}

/** Identifiant App Store de l'app (app.json → expo.extra.iosAppStoreId, chiffres seulement) : sans lui, storeUrl ne
 *  sait pas ouvrir la page de l'app sur iOS. */
export function iosAppStoreIdOf(extra: unknown): string | null {
  const v = (extra as { iosAppStoreId?: unknown } | null | undefined)?.iosAppStoreId
  const id = typeof v === 'number' ? String(v) : typeof v === 'string' ? v.trim() : ''
  return /^\d+$/.test(id) ? id : null
}
