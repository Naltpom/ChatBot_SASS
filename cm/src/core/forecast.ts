// FICHIER COPIÉ depuis shared/cm-core/forecast.ts : ne le modifiez pas ici (node shared/sync.mjs).
// KPI prédictifs du planning (vue Jour) : UNE seule source pour le site (cm/) et l'app (mobile/).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Lecture seule des deux côtés : les prévisions sont écrites par les routines (jeton de service) ou le MCP, jamais par
// une page du site ni par l'app (docs/CM_ROUTINES.md §12). Sans interface ni stockage : chaque projet dessine et retient
// le bouton à sa façon (localStorage / AsyncStorage), avec les règles d'ici.

/** KPI prédictif d'une publication (GET /calendar?predictions=1 → `forecast`) : fourchette par horizon et mesure,
 *  révision après la sortie, réel quand il est connu. */
export type ForecastMetric = 'views' | 'likes' | 'comments' | 'shares' | 'saves' | 'reach' | 'followers'
export interface ForecastKpi {
  horizon_h: number; metric: ForecastMetric; low: number; mid: number; high: number
  revised: { low: number; mid: number; high: number; made_at: string | null } | null
  actual: { value: number; age_h: number | null; source: string | null } | null
  hit: boolean | null
}
export interface Forecast {
  stage: 'pre' | 'early' | 'backtest'; made_at: string | null; as_of: string | null
  source: string; model: string | null; note: string | null; kpis: ForecastKpi[]
}

/** Bouton « Prévisions » : éteint par défaut, retenu sur l'appareil (comme le thème). Même clé des deux côtés. */
export const FORECAST_KEY = 'cm.planning.forecast'
/** Valeur stockée → bouton allumé ? (absente, illisible : éteint). */
export const parseShown = (v: string | null | undefined): boolean => v === '1'
export const shownValue = (on: boolean): string => (on ? '1' : '0')

export const HORIZONS = [24, 72, 168] as const
export const HORIZON_LABEL: Record<number, string> = { 24: '24 h', 72: '72 h', 168: '7 j' }
/** Mesures montrées, dans cet ordre (les autres restent dans l'API). */
export const SHOWN: ForecastMetric[] = ['views', 'likes', 'followers']
/** Libellés : clés françaises passées au `t` de chaque projet. */
export const METRIC_LABEL: Record<ForecastMetric, string> = {
  views: 'Vues', likes: 'J’aime', comments: 'Commentaires', shares: 'Partages', saves: 'Enregistrements',
  reach: 'Comptes touchés', followers: 'Abonnés (compte)',
}
export const STAGE_LABEL: Record<Forecast['stage'], string> = {
  pre: 'Prévision', early: 'Prévision révisée', backtest: 'Prévision après coup',
}
export type Verdict = 'hit' | 'over' | 'under'
export const VERDICT_MARK: Record<Verdict, string> = { hit: '✓', over: '↑', under: '↓' }
export const VERDICT_LABEL: Record<Verdict, string> = {
  hit: 'dans la fourchette', over: 'au-dessus de la fourchette', under: 'en dessous de la fourchette',
}

/** Tableau mesures × horizons (null : pas prédit). */
export function grid(f: Forecast): { metric: ForecastMetric; cells: (ForecastKpi | null)[] }[] {
  const at = new Map(f.kpis.map(k => [`${k.metric}:${k.horizon_h}`, k]))
  return SHOWN.filter(m => f.kpis.some(k => k.metric === m))
    .map(metric => ({ metric, cells: HORIZONS.map(h => at.get(`${metric}:${h}`) ?? null) }))
}

/** Réel par rapport à la fourchette : dans la fourchette, au-dessus, en dessous (null : pas encore connu). */
export function verdict(k: ForecastKpi): Verdict | null {
  if (!k.actual) return null
  return k.actual.value > k.high ? 'over' : k.actual.value < k.low ? 'under' : 'hit'
}

/** Fourchette courte : « 1,2 k – 4,5 k ». `fmt` : format des nombres (court). */
export function range(k: { low: number; high: number }, fmt: (n: number) => string): string {
  return k.low === k.high ? fmt(k.low) : `${fmt(k.low)} – ${fmt(k.high)}`
}

/** Source lisible (clé française) : « routine » ou « IA (MCP) ». */
export function sourceLabel(source: string): string {
  return source.startsWith('mcp:') ? 'IA (MCP)' : 'routine'
}

/** Part des réels connus dans leur fourchette, pour une liste de prévisions : {hits, known}. */
export function score(list: (Forecast | null | undefined)[]): { hits: number; known: number } {
  let hits = 0, known = 0
  for (const f of list) for (const k of f?.kpis || []) {
    const v = verdict(k)
    if (v) { known++; if (v === 'hit') hits++ }
  }
  return { hits, known }
}

/** Éléments d'une ligne du planning qui ont une prévision (une vidéo sur une ou plusieurs plateformes). */
export function withForecast<T extends { forecast?: Forecast | null }>(items: T[]): (T & { forecast: Forecast })[] {
  return items.filter((i): i is T & { forecast: Forecast } => !!i.forecast)
}
