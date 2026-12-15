// Calculs sans interface des écrans Stats, Vidéos et Fiche vidéo (testés avec Node) : échelle et tracés de la courbe,
// carte des créneaux, état d'un compte, totaux, nom des chiffres selon la plateforme. Jamais d'import de react-native ici.
import type { Account, Platform, SeriesPoint } from '../../lib/api'
import { isPlatform, platformDef, PLATFORM_IDS, type StatMetric } from '../../lib/platforms.ts'

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n > 1 ? many : one}`

// ——— Courbe (vues / abonnés empilés par plateforme) ———

/** Ordre des courbes : celui du registre partagé. */
export const CHART_PLATFORMS: Platform[] = [...PLATFORM_IDS]

/** Pas « rond » (1, 2, 5 × 10ⁿ) pour les graduations. */
export function niceStep(raw: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}

export interface ChartModel {
  series: SeriesPoint[]; platforms: Platform[]; totals: number[]; top: number; step: number; ticks: number[]
  areas: { platform: Platform; area: string; line: string }[]
  x: (i: number) => number; y: (v: number) => number
  pad: { l: number; r: number; t: number; b: number }
}

/** Prépare la courbe : départ au premier jour relevé, aires empilées, graduations. */
export function chartModel(all: SeriesPoint[], metric: 'views' | 'followers', w: number, h: number,
  pad = { l: 44, r: 8, t: 12, b: 26 }): ChartModel {
  const first = all.findIndex(pt => Object.values(pt.by_platform).some(v => v?.[metric] != null))
  const series = first > 0 ? all.slice(first) : first < 0 ? [] : all
  const platforms = CHART_PLATFORMS.filter(p => series.some(pt => pt.by_platform[p]?.[metric] != null))
  const val = (pt: SeriesPoint, p: Platform) => pt.by_platform[p]?.[metric] ?? 0
  const totals = series.map(pt => platforms.reduce((s, p) => s + val(pt, p), 0))
  const max = Math.max(1, ...totals)
  const step = niceStep(max / 4)
  const top = Math.ceil(max / step) * step
  const iw = Math.max(1, w - pad.l - pad.r), ih = Math.max(1, h - pad.t - pad.b)
  const x = (i: number) => pad.l + (series.length <= 1 ? iw / 2 : (i / (series.length - 1)) * iw)
  const y = (v: number) => pad.t + ih - (v / top) * ih
  const r = (n: number) => Math.round(n * 10) / 10
  let base = series.map(() => 0)
  const areas = platforms.map(p => {
    const lo = base, hi = series.map((pt, i) => lo[i] + val(pt, p))
    base = hi
    const upper = hi.map((v, i) => `${r(x(i))},${r(y(v))}`)
    const lower = lo.map((v, i) => `${r(x(i))},${r(y(v))}`).reverse()
    return { platform: p, area: upper.length ? `M${upper.join('L')}L${lower.join('L')}Z` : '', line: upper.length ? `M${upper.join('L')}` : '' }
  })
  const ticks = Array.from({ length: Math.round(top / step) + 1 }, (_, i) => i * step)
  return { series, platforms, totals, top, step, ticks, areas, x, y, pad }
}

/** Index du point le plus proche d'une abscisse (toucher la courbe). */
export function nearestIndex(px: number, n: number, w: number, pad: { l: number; r: number }): number {
  if (n <= 1) return 0
  const iw = Math.max(1, w - pad.l - pad.r)
  return Math.min(n - 1, Math.max(0, Math.round(((px - pad.l) / iw) * (n - 1))))
}

/** Résumé lu par le lecteur d'écran : premier et dernier jour, total, écart. */
export function chartSummary(m: Pick<ChartModel, 'series' | 'totals'>, label: string, fmt: (n: number) => string, fmtDay: (d: string) => string): string {
  const n = m.series.length
  if (!n) return `${label} : pas encore de relevé.`
  const a = m.totals[0], b = m.totals[n - 1]
  if (n === 1) return `${label} le ${fmtDay(m.series[0].day)} : ${fmt(b)}.`
  const diff = b - a
  return `${label} du ${fmtDay(m.series[0].day)} au ${fmtDay(m.series[n - 1].day)} : de ${fmt(a)} à ${fmt(b)}, ${diff >= 0 ? 'soit +' : 'soit '}${fmt(diff)}.`
}

// ——— Meilleurs moments : règles communes avec le site (core/socle/stats.ts, copie de shared/cm-core) ———

export { DOW, DOW_LONG, SLOTS, slotGrid as heatmap, type HeatCell } from '../../core/socle/stats.ts'

// ——— Comptes, vidéos ———

export function accountState(a: Pick<Account, 'needs_reconnect' | 'mode' | 'stats'>): { label: string; tone: 'ok' | 'warn' | 'danger' | 'muted' } {
  if (a.needs_reconnect) return { label: 'À reconnecter', tone: 'danger' }
  if (a.mode === 'routine') return { label: 'Routine', tone: 'muted' }
  if (a.stats?.error) return { label: 'Relevé en échec', tone: 'warn' }
  return { label: 'Connecté', tone: 'ok' }
}

type Nums = { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
export const interactions = (v: Nums) => (v.likes || 0) + (v.comments || 0) + (v.shares || 0) + (v.saves || 0)
export const engagement = (v: Nums) => (v.views ? interactions(v) / v.views : null)

/** Somme d'un champ sur plusieurs vidéos (null si aucune valeur connue). */
export function sumField<T>(rows: T[], get: (r: T) => number | null | undefined): number | null {
  const vals = rows.map(get).filter((x): x is number => x != null)
  return vals.length ? vals.reduce((a, b) => a + b, 0) : null
}

/** Part (0-100) d'une valeur dans un total, arrondie. */
export const share = (v: number | null | undefined, total: number | null | undefined) =>
  total ? Math.round((100 * (v || 0)) / total) : 0

/** URL absolue d'une ressource de l'API (ex. « /api/cm/assets/3/stream »). */
export const absoluteUrl = (base: string, path: string) => (/^https?:\/\//.test(path) ? path : base.replace(/\/$/, '') + (path.startsWith('/') ? path : `/${path}`))
/** La source est-elle servie par notre API (il faut alors la session) ? */
export const isOwnUrl = (base: string, url: string) => url.startsWith(base.replace(/\/$/, '') + '/')

// ——— Chiffres selon la plateforme (registre) ———

const VIEWS_TITLE: Record<string, string> = { vues: 'Vues', 'écoutes': 'Écoutes' }
const VIEWS_COUNT: Record<string, string> = { vues: '{n} vues', 'écoutes': '{n} écoutes' }
/** Clés i18n rendues par viewsWord, viewsTitle, viewsCount et postsKey (passées à t() par variable). */
export const VIEWS_KEYS = [...Object.keys(VIEWS_TITLE), ...Object.values(VIEWS_TITLE), ...Object.values(VIEWS_COUNT),
  '{n} épisodes', '{n} épisode', '{n} vidéos', '{n} vidéo']

/** Nom court du chiffre des vues (« écoutes » pour un podcast), clé i18n. */
export const viewsWord = (p: string): string => (isPlatform(p) && platformDef(p).metricShort?.views) || 'vues'
/** Titre de ce chiffre (tuile, colonne), clé i18n. */
export const viewsTitle = (p: string) => VIEWS_TITLE[viewsWord(p)] ?? 'Vues'
/** « {n} vues » ou « {n} écoutes », clé i18n. */
export const viewsCount = (p: string) => VIEWS_COUNT[viewsWord(p)] ?? '{n} vues'
/** Publications comptées en épisodes (plateforme qui accepte un son : podcast) plutôt qu'en vidéos ; clé i18n. */
export const postsKey = (p: string, n: number) => (isPlatform(p) && platformDef(p).kinds.includes('audio')
  ? (n > 1 ? '{n} épisodes' : '{n} épisode') : (n > 1 ? '{n} vidéos' : '{n} vidéo'))
/** La plateforme fournit-elle ce chiffre ? Plateforme inconnue : oui (rien n'est caché faute de registre). */
export const providesMetric = (p: string, m: StatMetric) => !isPlatform(p) || platformDef(p).metrics.includes(m)

/** Tris d'une liste de vidéos quand une plateforme est choisie ('' : toutes, rien ne change) : sans les chiffres
 *  qu'elle ne donne pas, vues nommées comme chez elle. `metricOf` : chiffre derrière chaque tri. */
export function videoSorts<S extends string>(options: [S, string][], platform: string, metricOf: Partial<Record<S, StatMetric>>): [S, string][] {
  if (!platform) return options
  return options
    .filter(([s]) => { const m = metricOf[s]; return !m || providesMetric(platform, m) })
    .map(([s, l]): [S, string] => (metricOf[s] === 'views' ? [s, viewsTitle(platform)] : [s, l]))
}

export type VideoField = 'views' | 'likes' | 'comments' | 'shares'
const VIDEO_FIELDS: [VideoField, string][] = [['views', 'Vues'], ['likes', 'J’aime'], ['comments', 'Commentaires'], ['shares', 'Partages']]
/** Chiffres de la fiche d'une vidéo publiée sur ces plateformes : ceux qu'au moins l'une fournit ; les vues prennent le
 *  nom commun à toutes (« Écoutes » pour des podcasts seuls), sinon « Vues ». */
export function videoFields(platforms: string[]): [VideoField, string][] {
  const titles = new Set(platforms.map(viewsTitle))
  return VIDEO_FIELDS
    .filter(([f]) => !platforms.length || platforms.some(p => providesMetric(p, f)))
    .map(([f, l]): [VideoField, string] => (f === 'views' && titles.size === 1 ? [f, [...titles][0]] : [f, l]))
}

// Phrase de résumé de la période : periodText de core/socle/stats.ts (commune avec le site).
