// Géométrie et valeurs des pièces communes de Clip Maker (courbe d'audience, curseur, durées), sans interface.
import { DURATIONS, durationIndex, type Clip, type Peak, type Source } from '../../../core/clip.ts'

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
