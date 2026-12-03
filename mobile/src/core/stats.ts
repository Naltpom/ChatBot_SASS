// FICHIER COPIÉ depuis shared/cm-core/stats.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles communes de l'écran Stats : UNE seule source pour le site (cm/, ordinateur et téléphone) et l'app (mobile/).
// Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et mobile/src/core/.
// Sans interface : chaque projet dessine ces données à sa façon (DOM ou React Native). Les textes passent par la
// fonction `t` du projet (même clé française des deux côtés, traduite par son dictionnaire) : jamais de texte en dur.
//
// Contenu commun, dans cet ordre : phrase de résumé, chiffres clés (avec évolution sur la période d'avant),
// alertes (publications en échec, comptes à reconnecter), « À retenir », courbe, vidéos qui marchent, par réseau,
// meilleurs moments, par groupe / par compte. Le site sur ordinateur ajoute un vrai tableau et la mise en page en
// colonnes ; l'app, tirer pour actualiser.
import type { Translate } from './i18n.ts'
import type { Platform } from './types'

/** La fonction de traduction de chaque projet (clé française, valeurs {nom}) : le type commun de i18n.ts, sous
 *  le nom court que les écrans Stats importent déjà. */
export type Tr = Translate
/** Mise en forme courte d'un nombre (« 12,3 k »). */
export type Fmt = (n: number | null | undefined) => string

/** Ce que ces règles lisent d'un point de la série jour par jour (/overview). */
export interface PointLike {
  day: string; views_gained?: number | null; followers_gained?: number | null
  by_platform: Partial<Record<Platform, { views_gained?: number | null; followers_gained?: number | null } | undefined>>
}

// ——— Périodes ———

/** Jours à demander à /overview : 2 périodes quand elles tiennent dans 365 jours (la 1re sert à comparer). */
export const overviewDays = (days: number) => (days * 2 <= 365 ? days * 2 : days)

/** Sépare la série en période affichée (days + 1 points : le 1er est la veille, sans gain compté) et période d'avant
 *  (ses `days` jours de gains), ou null si la série ne la contient pas. */
export function splitPeriods<T extends PointLike>(series: T[], days: number): { current: T[]; previous: T[] | null } {
  const current = series.slice(-(days + 1))
  const previous = series.length >= 2 * days + 1 ? series.slice(-(2 * days + 1), -(days + 1)).slice(1) : null
  return { current, previous: previous && previous.length ? previous : null }
}

/** Somme des gains du jour (null si aucun jour connu). `current` : le 1er point (veille) est ignoré. */
export function sumGained(points: PointLike[], field: 'views_gained' | 'followers_gained', skipFirst = false): number | null {
  let total: number | null = null
  for (const p of skipFirst ? points.slice(1) : points) if (p[field] != null) total = (total ?? 0) + (p[field] as number)
  return total
}

/** Évolution relative (0,12 = +12 %) ; null si la période d'avant est inconnue ou nulle. */
export function trend(now: number | null | undefined, before: number | null | undefined): number | null {
  if (now == null || before == null || before === 0) return null
  return (now - before) / Math.abs(before)
}

/** « +12 % », « −3,4 % » (une décimale sous 10 %). */
export function trendText(r: number, locale?: string): string {
  const v = Math.abs(r * 100).toLocaleString(locale, { maximumFractionDigits: Math.abs(r) < 0.1 ? 1 : 0 })
  return `${r > 0 ? '+' : r < 0 ? '−' : ''}${v} %`
}

export type Gains = Partial<Record<Platform, { views: number | null; followers: number | null }>>

/** Gains de la période par plateforme (somme des gains du jour, compte par compte). Le 1er point (veille) est ignoré. */
export function gainsByPlatform(current: PointLike[]): { gains: Gains; total: number } {
  const gains: Gains = {}
  for (const pt of current.slice(1)) {
    for (const [p, v] of Object.entries(pt.by_platform) as [Platform, { views_gained?: number | null; followers_gained?: number | null } | undefined][]) {
      if (!v) continue
      const g = gains[p] ??= { views: null, followers: null }
      if (v.views_gained != null) g.views = (g.views ?? 0) + v.views_gained
      if (v.followers_gained != null) g.followers = (g.followers ?? 0) + v.followers_gained
    }
  }
  const total = Object.values(gains).reduce((s, g) => s + (g?.views ?? 0), 0)
  return { gains, total }
}

/** Part (0-1) d'une valeur dans un total ; null sans total. */
export const shareOf = (v: number | null | undefined, total: number | null | undefined) => (total ? (v || 0) / total : null)
/** Part (0-100) d'une valeur dans un total, arrondie (largeur d'une barre, « 13 % du total ») ; 0 sans total. */
export const sharePct = (v: number | null | undefined, total: number | null | undefined) =>
  total ? Math.round((100 * (v || 0)) / total) : 0

// ——— Courbes : graduations ———
// Seul le pas des graduations est commun : la courbe de l'app (aires empilées, chartModel) et celle du site (lignes,
// valeurs négatives possibles, ViewsChart) se dessinent différemment, volontairement.

/** Pas « rond » (1, 2, 5 × 10ⁿ) pour les graduations, au moins 1. */
export function niceStep(raw: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}

// ——— Vidéos : totaux et interactions ———

/** Chiffres d'une vidéo (null : non fourni par la plateforme). */
export type VideoNums = { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null }
/** Interactions : j'aime, commentaires, partages et enregistrements (inconnu = 0). */
export const interactions = (v: VideoNums) => (v.likes || 0) + (v.comments || 0) + (v.shares || 0) + (v.saves || 0)
/** Taux d'engagement (0-1) : interactions sur vues ; null sans vue. */
export const engagement = (v: VideoNums) => (v.views ? interactions(v) / v.views : null)

/** Somme d'un champ sur plusieurs vidéos (fiche vidéo, toutes plateformes) ; null si aucune valeur connue, pour
 *  afficher « — » plutôt qu'un 0 trompeur. */
export function sumField<T>(rows: T[], get: (r: T) => number | null | undefined): number | null {
  const vals = rows.map(get).filter((x): x is number => x != null)
  return vals.length ? vals.reduce((a, b) => a + b, 0) : null
}

// ——— Meilleurs moments (jour × tranche de 3 h, heure locale) ———

export const DOW = ['lun', 'mar', 'mer', 'jeu', 'ven', 'sam', 'dim']
export const DOW_LONG = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
export const SLOTS = ['0h', '3h', '6h', '9h', '12h', '15h', '18h', '21h']

export interface HeatCell { n: number; views: number; avg: number; level: number }
export interface Slot { d: number; s: number; avg: number }
export interface SlotGrid { grid: HeatCell[][]; best: Slot | null; mean: number; count: number; empty: boolean }

/** Vues moyennes par jour × tranche de 3 h. `level` (0,18 à 1) : intensité de la case. Meilleur créneau : au moins
 *  2 vidéos dès 10 vidéos relevées (une seule vidéo chanceuse ne fait pas un créneau), sinon le meilleur tout court. */
export function slotGrid(posts: { published_at: string; views: number | null }[]): SlotGrid {
  const grid: HeatCell[][] = Array.from({ length: 7 }, () => Array.from({ length: 8 }, () => ({ n: 0, views: 0, avg: 0, level: 0 })))
  let all = 0, count = 0
  for (const p of posts) {
    if (p.views == null) continue
    const d = new Date(p.published_at)
    const c = grid[(d.getDay() + 6) % 7][Math.floor(d.getHours() / 3)]
    c.n++; c.views += p.views; all += p.views; count++
  }
  let max = 1
  grid.forEach(row => row.forEach(c => { if (c.n) { c.avg = c.views / c.n; max = Math.max(max, c.avg) } }))
  const minN = count >= 10 ? 2 : 1
  let best: Slot | null = null
  grid.forEach((row, d) => row.forEach((c, s) => {
    if (!c.n) return
    c.level = 0.18 + 0.82 * (c.avg / max)
    if (c.n >= minN && (!best || c.avg > best.avg)) best = { d, s, avg: c.avg }
  }))
  return { grid, best, mean: count ? all / count : 0, count, empty: count === 0 }
}

/** « dimanche entre 21 h et 24 h ». */
export const slotText = (t: Tr, b: Slot) => t('{day} entre {from} h et {to} h', { day: t(DOW_LONG[b.d]), from: b.s * 3, to: b.s * 3 + 3 })

// ——— Phrase de résumé ———

/** « Ces 30 derniers jours : 12 vidéos publiées sur 3 réseaux, 45 k vues, +230 abonnés. » */
export function periodText(t: Tr, fmt: Fmt, days: number, tot: { posts: number; views: number | null; followers_delta: number | null }, networks: number): string {
  const head = days === 365 ? t('Cette année') : t('Ces {n} derniers jours', { n: days })
  if (!tot.posts) return t('{head} : aucune vidéo publiée pour l’instant.', { head })
  const first = tot.posts > 1 ? t('{n} vidéos publiées', { n: tot.posts }) : t('{n} vidéo publiée', { n: tot.posts })
  const parts = [networks > 1 ? `${first} ${t('sur {n} réseaux', { n: networks })}` : first]
  if (tot.views != null) parts.push(t('{n} vues', { n: fmt(tot.views) }))
  if (tot.followers_delta) parts.push(t('{n} abonnés', { n: `${tot.followers_delta > 0 ? '+' : '−'}${fmt(Math.abs(tot.followers_delta))}` }))
  return t('{head} : {parts}.', { head, parts: parts.join(', ') })
}

// ——— À retenir ———

/** Un morceau de phrase : `strong` = en gras. */
export interface Part { text: string; strong?: boolean }
export type InsightKind = 'best_video' | 'best_slot' | 'platform_share' | 'grower' | 'idle'
/** `to` : où mène la ligne (« video:12 » = fiche de la vidéo 12, « planning »). */
export interface Insight { kind: InsightKind; parts: Part[]; to?: string }

/** Où mène une ligne « À retenir » : chaque projet en fait son adresse (site : /planning, /videos/12 ; app : l'onglet
 *  Planning, /video/12). null : ligne sans lien (ou destination inconnue d'un serveur plus récent). */
export type InsightTarget = { kind: 'planning' } | { kind: 'video'; id: string }
export function insightTarget(to: string | null | undefined): InsightTarget | null {
  if (to === 'planning') return { kind: 'planning' }
  if (to?.startsWith('video:')) return { kind: 'video', id: to.slice(6) }
  return null
}

export interface InsightInput {
  days: number
  /** Meilleure vidéo de la période (la plus vue). */
  top?: { id: number; title: string | null; account_name: string | null; platform: Platform; views: number | null } | null
  slots: SlotGrid
  gains: Gains; gainedTotal: number
  accounts: { name: string | null; posts: number; followers_delta: number | null }[]
  platformLabel: (p: Platform) => string
}

/** 2 à 4 constats tirés des chiffres, du plus utile au moins utile ; rien d'inventé : chaque ligne a son seuil. */
export function insights(t: Tr, fmt: Fmt, num: Fmt, x: InsightInput, locale?: string): Insight[] {
  const out: Insight[] = []
  const v = x.top
  if (v && v.views) out.push({ kind: 'best_video', to: `video:${v.id}`, parts: [
    { text: `${t('Meilleure vidéo :')} ` }, { text: `« ${v.title || t('Sans titre')} »`, strong: true },
    { text: ` ${t('({account}), {n} vues.', { account: v.account_name || x.platformLabel(v.platform), n: fmt(v.views) })}` }] })
  const b = x.slots.best
  if (b && x.slots.mean > 0 && x.slots.count >= 6) {
    const ratio = b.avg / x.slots.mean
    if (ratio >= 1.3) out.push({ kind: 'best_slot', parts: [
      { text: `${t('Publiées le')} ` }, { text: slotText(t, b), strong: true },
      { text: `, ${t('vos vidéos font {x} fois plus de vues que la moyenne.', { x: ratio.toLocaleString(locale, { maximumFractionDigits: 1 }) })}` }] })
  }
  const shares = (Object.entries(x.gains) as [Platform, { views: number | null }][]).filter(([, g]) => g?.views).sort((a, c) => (c[1].views ?? 0) - (a[1].views ?? 0))
  if (shares.length >= 2 && x.gainedTotal > 0) {
    const [p, g] = shares[0]
    const share = (g.views ?? 0) / x.gainedTotal
    if (share >= 0.4) out.push({ kind: 'platform_share', parts: [
      { text: x.platformLabel(p), strong: true }, { text: ` ${t('fait {p} de vos vues sur la période.', { p: `${Math.round(share * 100)} %` })}` }] })
  }
  if (x.accounts.length > 1) {
    const grower = x.accounts.filter(a => (a.followers_delta ?? 0) > 0).sort((a, c) => (c.followers_delta ?? 0) - (a.followers_delta ?? 0))[0]
    if (grower) out.push({ kind: 'grower', parts: [
      { text: `${t('Plus forte progression :')} ` }, { text: grower.name || '—', strong: true },
      { text: `, ${t('{n} abonnés.', { n: `+${num(grower.followers_delta)}` })}` }] })
    const idle = x.accounts.filter(a => !a.posts).length
    if (idle) out.push({ kind: 'idle', to: 'planning', parts: [{ text: idle > 1
      ? t('{n} comptes n’ont rien publié en {d} jours.', { n: idle, d: x.days })
      : t('{n} compte n’a rien publié en {d} jours.', { n: idle, d: x.days }) }] })
  }
  return out.slice(0, 4)
}

// ——— Par groupe / par compte ———

/** Tableau par groupe dès 2 groupes dans le périmètre (agences) ; sinon par compte. */
export const breakdownMode = (groups: number, pref: 'groups' | 'accounts' | null): 'groups' | 'accounts' =>
  groups >= 2 ? (pref ?? 'groups') : 'accounts'

/** Lignes actives d'abord ; celles sans publication sur la période à part (repliées par défaut). */
export function splitIdle<T extends { posts: number }>(rows: T[]): { active: T[]; idle: T[] } {
  return { active: rows.filter(r => r.posts > 0), idle: rows.filter(r => !r.posts) }
}

/** Lignes montrées avant « Voir plus » : 10 sur ordinateur, 5 sur téléphone et dans l'app. */
export const BREAKDOWN_PAGE = { wide: 10, narrow: 5 }
