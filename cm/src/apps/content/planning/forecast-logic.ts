// KPI prédictifs du planning (vue Jour) : règles communes dans core/socle/forecast.ts (shared/cm-core, aussi dans l'app) ;
// ici seulement le bouton retenu dans le navigateur (localStorage). Tests : forecast-logic.test.ts.
import { FORECAST_KEY, parseShown, shownValue } from '../../../core/socle/forecast.ts'

export * from '../../../core/socle/forecast.ts'

/** Bouton « Prévisions » : éteint par défaut, retenu sur cet appareil (comme le thème). */
export function readShown(store: Pick<Storage, 'getItem'> | null | undefined): boolean {
  try { return parseShown(store?.getItem(FORECAST_KEY)) } catch { return false }
}
export function saveShown(store: Pick<Storage, 'setItem'> | null | undefined, on: boolean): void {
  try { store?.setItem(FORECAST_KEY, shownValue(on)) } catch { /* stockage refusé */ }
}
