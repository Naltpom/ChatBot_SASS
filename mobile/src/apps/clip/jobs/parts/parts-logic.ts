// Géométrie et valeurs des pièces communes de Clip Maker (courbe d'audience, curseur, durées, programmation
// automatique), sans interface.
import { DURATIONS, durationIndex, type Clip, type Peak, type Source } from '../../../../core/apps/clip/jobs/clip.ts'
import { AUTO_PROBLEM, SERIES_PROBLEM, accountKey } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import type { Creator, CreatorInfo } from '../../../../lib/api'

/** Durée de référence de la courbe : celle donnée, sinon celle de la fiche, sinon la fin de la courbe. */
export function heatDuration(source: Source | null | undefined, duration: number | null | undefined): number {
  const hm = source?.heatmap || []
  const last = hm.at(-1)
  return duration || source?.duration || (last ? last[1] : 0)
}

/** Bandes des clips sur une courbe de `width` points ; `minWidth` : un clip très court reste visible. */
export function heatBands(clips: readonly Pick<Clip, 'id' | 'start' | 'end'>[], duration: number, width: number, minWidth = 2):
  { id: string; x: number; w: number }[] {
  if (!duration || width <= 0) return []
  return clips.map(c => ({ id: c.id, x: c.start / duration * width, w: Math.max(minWidth, (c.end - c.start) / duration * width) }))
}

/** Les `n` premiers pics de la fiche, placés sur la courbe (même hauteur que `heatmapPath`). */
export function heatPeaks(peaks: readonly Peak[] | null | undefined, duration: number, width: number, height: number, n = 5):
  { t: number; x: number; y: number }[] {
  if (!duration || !peaks) return []
  return peaks.slice(0, n).map(p => ({ t: p.t, x: p.t / duration * width, y: height - p.value * (height - 2) }))
}

const decimals = (step: number) => (String(step).split('.')[1] || '').length

/** Valeur ramenée dans [min, max] et sur un multiple de `step` compté depuis `min`. */
export function snapValue(v: number, min: number, max: number, step: number): number {
  const raw = step > 0 ? min + Math.round((v - min) / step) * step : v
  return Number(Math.min(max, Math.max(min, raw)).toFixed(decimals(step)))
}

/** Valeur d'un curseur touché à `x` points du bord gauche d'une piste de `width` points. */
export function sliderValue(x: number, width: number, min: number, max: number, step: number): number {
  const f = width > 0 ? Math.min(1, Math.max(0, x / width)) : 0
  return snapValue(min + f * (max - min), min, max, step)
}

/** Position (0-1) d'une valeur sur la piste. */
export const sliderFraction = (v: number, min: number, max: number): number =>
  max > min ? Math.min(1, Math.max(0, (v - min) / (max - min))) : 0

/** Préréglage de durée choisi (indice dans DURATIONS), ou « autre » pour une durée hors préréglages. */
export function durationChoice(minSec: number, maxSec: number): string {
  const i = durationIndex(minSec, maxSec)
  return i < 0 ? 'autre' : String(i)
}

/** Durées min et max d'un préréglage ; null pour « autre » ou un indice inconnu. */
export function durationOf(choice: string): { min_sec: number; max_sec: number } | null {
  const d = /^\d+$/.test(choice) ? DURATIONS[Number(choice)] : undefined
  return d ? { min_sec: d[1], max_sec: d[2] } : null
}

/** Jetons en milliers, arrondis (détail des coûts). */
export const kTokens = (n: number | null | undefined): number => Math.round((n || 0) / 1000)

/** Bornes de « Clips par jour » (mêmes que l'API). */
export const PER_DAY_MIN = 1
export const PER_DAY_MAX = 24
export const clampPerDay = (n: number): number => Math.max(PER_DAY_MIN, Math.min(PER_DAY_MAX, Math.round(n) || PER_DAY_MIN))

type Org = { org_id?: number | null }

/** Compte de la case « Programmer automatiquement » : coché, ou grisé parce qu'il est dans un autre espace que les
 *  comptes déjà cochés (une publication appartient à un seul espace). */
export function autoAccountState(a: { platform: string; id: number } & Org, picked: readonly string[], chosen: readonly Org[]):
  { on: boolean; other: boolean } {
  const on = picked.includes(accountKey(a))
  return { on, other: !on && chosen.length > 0 && (a.org_id ?? null) !== (chosen[0].org_id ?? null) }
}

/** Options du créateur TikTok d'un compte, ou l'erreur de leur lecture. */
export type CreatorResult = CreatorInfo | { error: string }

/** Comptes TikTok choisis : créateurs lus et prêts, comptes qui ne peuvent pas publier (message de TikTok ou de la
 *  lecture ; null = pas de message), lecture encore en cours. */
export function tiktokCreators<A extends { platform: string; id: number }>(chosen: readonly A[],
  creators: Readonly<Record<number, CreatorResult | undefined>>):
  { accounts: A[]; ready: Creator[]; issues: { account: A; message: string | null }[]; loading: boolean } {
  const accounts = chosen.filter(a => a.platform === 'tiktok')
  const ready: Creator[] = []
  const issues: { account: A; message: string | null }[] = []
  for (const a of accounts) {
    const ci = creators[a.id]
    if (!ci) continue
    if ('error' in ci) issues.push({ account: a, message: ci.error || null })
    else if (ci.can_post && ci.creator) ready.push(ci.creator)
    else issues.push({ account: a, message: ci.message || null })
  }
  return { accounts, ready, issues, loading: accounts.some(a => !creators[a.id]) }
}

export type AutoProblemPlace = 'accounts' | 'range' | 'tiktok' | 'other'

/** Problèmes de la programmation automatique rangés sous le contrôle à corriger : comptes, plage horaire, visibilité
 *  TikTok ; le reste en bas de la section. */
export function autoProblemsAt(problems: readonly string[]): Record<AutoProblemPlace, string[]> {
  const out: Record<AutoProblemPlace, string[]> = { accounts: [], range: [], tiktok: [], other: [] }
  for (const x of problems) {
    const at: AutoProblemPlace = x === SERIES_PROBLEM.noAccount || x === SERIES_PROBLEM.spaces ? 'accounts'
      : x === SERIES_PROBLEM.range ? 'range' : x === AUTO_PROBLEM.privacy ? 'tiktok' : 'other'
    out[at].push(x)
  }
  return out
}
