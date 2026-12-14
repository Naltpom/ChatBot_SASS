// FICHIER COPIÉ depuis shared/cm-core/socle/forecast.ts : ne le modifiez pas ici (node shared/sync.mjs).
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
  reach: 'Comptes touchés', followers: 'Nouveaux abonnés',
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

// ---- Lecture (Nathan, 04/12/2026 : « je ne comprends pas ce qui est la prévision et le chiffre réel ») ----
// Le réel est le gros chiffre, coloré : vert mieux que prévu, bleu comme prévu, rouge moins bien. La prévision est en
// violet : barre de la fourchette, trait du chiffre le plus probable. Avant l'horizon : « dans 2 j », en gris.

/** Ton d'un réel : au-dessus de la fourchette = mieux, dedans = comme prévu, en dessous = moins bien. */
export type Tone = 'good' | 'normal' | 'bad'
export const TONE: Record<Verdict, Tone> = { over: 'good', hit: 'normal', under: 'bad' }
export const TONE_LABEL: Record<Tone, string> = { good: 'Mieux que prévu', normal: 'Comme prévu', bad: 'Moins bien que prévu' }
export const tone = (k: ForecastKpi): Tone | null => { const v = verdict(k); return v ? TONE[v] : null }
export const HORIZON_LONG: Record<number, string> = { 24: 'Après 24 h', 72: 'Après 72 h', 168: 'Après 7 jours' }

/** Bilan d'une prévision : ton des vues au dernier horizon connu (null : aucun réel encore). */
export function overall(f: Forecast): Tone | null {
  const known = f.kpis.filter(k => k.metric === 'views' && k.actual).sort((a, b) => b.horizon_h - a.horizon_h)
  return known.length ? tone(known[0]) : null
}

/** Échelle commune des barres d'une mesure (0 → max des fourchettes et des réels, avec une marge). */
export function scale(cells: (ForecastKpi | null)[]): number {
  let m = 0
  for (const k of cells) if (k) m = Math.max(m, k.high, k.actual?.value ?? 0)
  return m > 0 ? m * 1.08 : 1
}
/** Position en % sur la barre (0–100). */
export const pct = (v: number, max: number): number => Math.max(0, Math.min(100, (v / max) * 100))

/** Temps restant avant l'horizon (clé française et valeurs) ; null si l'horizon est passé ou l'heure inconnue. */
export function until(at: string | null | undefined, h: number, now = Date.now()): { key: string; n: number } | null {
  const t0 = at ? Date.parse(at) : NaN
  if (!Number.isFinite(t0)) return null
  const left = t0 + h * 3_600_000 - now
  if (left <= 0) return null
  const hours = Math.ceil(left / 3_600_000)
  return hours < 48 ? { key: 'dans {n} h', n: hours } : { key: 'dans {n} j', n: Math.ceil(hours / 24) }
}

/** Origine lisible de la note du modèle : « d’après 102 vidéos du compte » (null : rien de lisible). */
export function basis(note: string | null | undefined): { key: string; n: number } | null {
  const m = /(\d+)\s+vidéos antérieures/.exec(note || '')
  return m ? { key: 'd’après {n} vidéos du compte', n: Number(m[1]) } : null
}

/** Valeur arrondie ; abonnés avec leur signe (« +3 »). */
export function signed(metric: ForecastMetric, v: number, fmt: (n: number) => string): string {
  const r = Math.round(v)
  return metric === 'followers' && r >= 0 ? `+${fmt(r)}` : fmt(r)
}

/** Réseaux suivis par les prévisions (les autres n'ont pas de chiffres de vues exploitables). */
export const FORECAST_PLATFORMS = ['instagram', 'tiktok', 'youtube']

/** Pourquoi une publication n'a pas de prévision (clé française) : réseau non suivi, pas encore calculée (à venir),
 *  ou pas assez de vidéos avant elle (les vidéos passées ont toutes une prévision après coup, reconstituée au besoin). */
export function missingReason(platforms: string[], at: string | null | undefined, now = Date.now()): string {
  if (!platforms.some(p => FORECAST_PLATFORMS.includes(p))) return 'Pas de prévision sur ce réseau : il n’y a pas assez de chiffres de vues pour en faire.'
  const t0 = at ? Date.parse(at) : NaN
  if (Number.isFinite(t0) && t0 > now) return 'Pas encore de prévision : elle est calculée chaque soir à 20 h pour les vidéos programmées par les routines (pas pour une publication ajoutée à la main).'
  return 'Pas de prévision : pas assez de vidéos sorties avant elle sur ce compte (3 au moins).'
}

/** Chiffre réel du moment d'une publication sortie (vues de cm, relevées d'heure en heure) et son âge en jours :
 *  le réel des jours suivants même quand l'horizon n'a pas de relevé à lui (vidéos d'avant les prévisions). */
export function today(item: { at?: string | null; views?: number | null }, now = Date.now()): { views: number; days: number } | null {
  const t0 = item.at ? Date.parse(item.at) : NaN
  if (!Number.isFinite(t0) || t0 > now || item.views == null) return null
  return { views: item.views, days: Math.floor((now - t0) / 86_400_000) }
}

/** Prévision reconstituée après coup (vidéo sortie avant les relevés datés : vidéos d'avant avec leurs derniers chiffres). */
export const rebuilt = (f: Forecast): boolean => !!f.model?.includes('reconstituee')

/** Pied de carte (clé française, {date}) : quand et comment la prévision a été faite. */
export function footKey(f: Forecast): string {
  if (f.stage === 'backtest') return rebuilt(f)
    ? 'Reconstituée après coup : les vidéos sorties avant elle comptent avec leurs derniers chiffres,'
    : 'Calculée après coup avec les seuls chiffres d’avant la sortie,'
  return f.made_at ? 'Prévu le {date}' : 'Prévision'
}
