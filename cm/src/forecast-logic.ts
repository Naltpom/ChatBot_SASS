// KPI prédictifs du planning (vue Jour) : règles sans navigateur (testées : forecast-logic.test.ts).
// Les prévisions sont en lecture seule ici : écrites par les routines (jeton de service) ou le MCP, jamais par l'app.
import type { Forecast, ForecastKpi, ForecastMetric } from './api'

/** Bouton « Prévisions » : éteint par défaut, retenu sur cet appareil (comme le thème). */
export const FORECAST_KEY = 'cm.planning.forecast'
export function readShown(store: Pick<Storage, 'getItem'> | null | undefined): boolean {
  try { return store?.getItem(FORECAST_KEY) === '1' } catch { return false }
}
export function saveShown(store: Pick<Storage, 'setItem'> | null | undefined, on: boolean): void {
  try { store?.setItem(FORECAST_KEY, on ? '1' : '0') } catch { /* stockage refusé */ }
}

export const HORIZONS = [24, 72, 168] as const
export const HORIZON_LABEL: Record<number, string> = { 24: '24 h', 72: '72 h', 168: '7 j' }
/** Mesures montrées, dans cet ordre (les autres restent dans l'API). */
export const SHOWN: ForecastMetric[] = ['views', 'likes', 'followers']
export const METRIC_LABEL: Record<ForecastMetric, string> = {
  views: 'Vues', likes: 'J’aime', comments: 'Commentaires', shares: 'Partages', saves: 'Enregistrements',
  reach: 'Comptes touchés', followers: 'Abonnés (compte)',
}
export const STAGE_LABEL: Record<Forecast['stage'], string> = {
  pre: 'Prévision', early: 'Prévision révisée', backtest: 'Prévision après coup',
}

/** Tableau mesures × horizons (null : pas prédit). */
export function grid(f: Forecast): { metric: ForecastMetric; cells: (ForecastKpi | null)[] }[] {
  const at = new Map(f.kpis.map(k => [`${k.metric}:${k.horizon_h}`, k]))
  return SHOWN.filter(m => f.kpis.some(k => k.metric === m))
    .map(metric => ({ metric, cells: HORIZONS.map(h => at.get(`${metric}:${h}`) ?? null) }))
}

/** Réel par rapport à la fourchette : dans la fourchette, au-dessus, en dessous (null : pas encore connu). */
export function verdict(k: ForecastKpi): 'hit' | 'over' | 'under' | null {
  if (!k.actual) return null
  return k.actual.value > k.high ? 'over' : k.actual.value < k.low ? 'under' : 'hit'
}

/** Fourchette courte : « 1,2 k – 4,5 k ». `fmt` : format des nombres (court). */
export function range(k: { low: number; high: number }, fmt: (n: number) => string): string {
  return k.low === k.high ? fmt(k.low) : `${fmt(k.low)} – ${fmt(k.high)}`
}

/** Source lisible : « routine » ou « IA (MCP) ». */
export function sourceLabel(source: string): string {
  return source.startsWith('mcp:') ? 'IA (MCP)' : 'routine'
}

/** Part des réels connus dans leur fourchette, pour une liste de prévisions : {hits, known}. */
export function score(list: (Forecast | undefined)[]): { hits: number; known: number } {
  let hits = 0, known = 0
  for (const f of list) for (const k of f?.kpis || []) {
    const v = verdict(k)
    if (v) { known++; if (v === 'hit') hits++ }
  }
  return { hits, known }
}
