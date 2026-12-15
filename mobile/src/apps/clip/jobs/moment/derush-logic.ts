// Section Dérush de l'onglet Moment, sans interface : coupes à refaire, choix du rythme, place des coupes sur la frise du
// moment et coupe sous le doigt.
import type { Clip, Cut, DerushRhythm } from '../../../../core/apps/clip/jobs/clip.ts'
import { DERUSH_CHOICES, RHYTHM_LABEL, isDerushOn } from '../../../../core/apps/clip/editor/clip-derush.ts'

/** Ce qui fait changer les coupes : bornes et réglages. */
export const derushKey = (c: Pick<Clip, 'start' | 'end' | 'derush'>): string => JSON.stringify([c.start, c.end, c.derush ?? null])

/** Coupes calculées pour d'autres bornes ou d'autres réglages ; `computed` : clé notée au calcul, absente si inconnue. */
export const derushStale = (c: Pick<Clip, 'start' | 'end' | 'derush' | 'cuts'>, computed: string | undefined): boolean =>
  isDerushOn(c) && (c.cuts || []).length > 0 && computed !== undefined && computed !== derushKey(c)

/** Rythmes proposés ; « Personnalisé » seulement quand il est en cours (on ne le choisit pas, on y arrive). */
export const rhythmOptions = (current: DerushRhythm): [DerushRhythm, string][] =>
  current === 'custom' ? [...DERUSH_CHOICES, ['custom', RHYTHM_LABEL.custom]] : [...DERUSH_CHOICES]

export interface CutBox { index: number; x: number; w: number; active: boolean; proposal: boolean }

/** Largeur minimale d'une coupe dessinée (px) : une coupe de quelques centièmes resterait invisible. */
export const CUT_MIN_PX = 3

/** Coupes sur une frise de `width` px qui va de `from` à `to` (s), rognées à la frise ; hors de la frise : absentes. */
export function cutBoxes(cuts: readonly Cut[] | null | undefined, from: number, to: number, width: number): CutBox[] {
  const span = to - from
  if (!(span > 0) || !(width > 0)) return []
  return (cuts || []).flatMap((c, index) => {
    const a = Math.max(c.start, from), b = Math.min(c.end, to)
    if (b <= a) return []
    const x = (a - from) / span * width
    return [{ index, x, w: Math.max(CUT_MIN_PX, (b - a) / span * width), active: c.active, proposal: c.kind === 'off_topic' && !c.active }]
  })
}

/** Coupe sous le doigt : celle qui contient `x`, sinon la plus proche à moins de `tolerance` px ; null sinon. */
export function cutAt(boxes: readonly CutBox[], x: number, tolerance: number): number | null {
  let best: { index: number; gap: number } | null = null
  for (const b of boxes) {
    const gap = x < b.x ? b.x - x : x > b.x + b.w ? x - b.x - b.w : 0
    if (gap <= tolerance && (!best || gap < best.gap)) best = { index: b.index, gap }
  }
  return best ? best.index : null
}
