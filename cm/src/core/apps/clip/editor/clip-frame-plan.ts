// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-frame-plan.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : plan de cadrage réellement rendu (`clip.frame_plan`, docs/PROTO_CUT.md « Plan de cadrage gardé sur le
// clip »), commun au site et à l'app : instant du clip.mp4 → instant de la source, cadre et image 9:16 à un instant,
// plan encore valable pour le clip en cours, texte du panneau de la vidéo d'origine, recalage de la source sur le MP4.
import type { Box, Clip, Composition, FramePlan, FrameSettings, Layer } from '../jobs/clip.ts'
import { OUT_H, OUT_W, compositionFrame, cropBox, effectAt, screenFrame, takenPx } from './clip-compose.ts'
import type { Frame } from './clip-compose.ts'
import { activeSpans } from './clip-derush.ts'

export type Span = [number, number]

/** Réglages qui décident du cadrage rendu ; le plan ne vaut que s'ils n'ont pas changé. */
export const FRAME_SETTINGS = ['start', 'end', 'layout', 'crop_x', 'target', 'composition', 'derush', 'cuts'] as const

/** Instant `t` du clip final (s depuis son début) → instant de la source, comme cuts.to_source : `t` borné au clip ;
 *  un instant pile sur une coupe tombe au début du passage suivant. */
export function toSource(t: number, kept: readonly Span[]): number {
  for (let n = 0; n < kept.length; n++) {
    const [a, b] = kept[n]
    if (t < b - a - 1e-9 || n === kept.length - 1) return a + Math.min(Math.max(t, 0), b - a)
    t -= b - a
  }
  return 0
}

/** Passages gardés d'un clip d'après ses coupes actives, en s de la source (cuts.kept_ranges sans calage sur les
 *  images). */
export function keptRanges(c: Pick<Clip, 'start' | 'end' | 'derush' | 'cuts'>): Span[] {
  const out: Span[] = []
  let t = c.start
  for (const [a, b] of activeSpans(c)) {
    if (a > t + 1e-6) out.push([t, a])
    t = Math.max(t, b)
  }
  if (c.end > t + 1e-6) out.push([t, c.end])
  return out
}

/** Instant `t` du clip.mp4 → instant de la source. Le plan décrit le MP4 rendu : ses passages gardés, sinon ses
 *  bornes. Sans plan, les passages du clip d'après ses coupes, bords non calés sur les images : chaque coupe décale
 *  la suite de moins de deux images, décalages qui s'ajoutent d'une coupe à l'autre. */
export function clipToSource(clip: Clip, t: number): number {
  const plan = clip.frame_plan
  if (plan?.settings) return toSource(t, plan.kept ?? [[plan.settings.start, plan.settings.end]])
  return toSource(t, keptRanges(clip))
}

/** Centre x du plan en escalier à `rel` s du début du moment : dernier plan commencé, un plan vaut dès son instant, le
 *  premier vaut aussi avant (reframe.crop_filter). */
export function shotAt(shots: readonly Span[], rel: number): number | null {
  if (!shots.length) return null
  let x = shots[0][1]
  for (let i = 1; i < shots.length && rel >= shots[i][0]; i++) x = shots[i][1]
  return x
}

// round de Python : un demi tombe sur l'entier pair (202,5 → 202).
function roundHalfEven(v: number): number {
  const f = Math.floor(v), d = v - f
  return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1
}

/** Cadre 9:16 du plan (parts de la source) à l'instant `abs` de la source, au pixel près de reframe.crop_filter
 *  (largeur paire, x tronqué) ; null hors recadrage ou sans taille de source. */
export function planCropBox(plan: FramePlan, abs: number): Box | null {
  const x = plan.kind === 'crop' ? shotAt(plan.shots ?? [], abs - plan.settings.start) : null
  const { w, h } = plan.source ?? { w: 0, h: 0 }
  if (x == null || !(w > 0 && h > 0)) return null
  const ratio = OUT_W / OUT_H
  const cw = Math.min(w, roundHalfEven(h * ratio / 2) * 2)
  const ch = cw < w ? h : roundHalfEven(w / ratio / 2) * 2
  const px = Math.trunc(Math.min(Math.max(x * w - cw / 2, 0), w - cw))
  const py = Math.max(0, Math.floor((h - ch) / 2))
  return { x: px / w, y: py / h, w: cw / w, h: ch / h }
}

/** Composition telle que rendue : calques à taille fixe si le rendu a dû s'en passer. */
export function renderedComposition(plan: FramePlan): Composition | null {
  const comp = plan.settings.composition
  if (!comp || !plan.fixed_size) return comp
  return { ...comp, layers: comp.layers.map(l => ({ ...l, follow_size: false })) }
}

/** Zone vraiment prise par un calque à l'instant `abs` de la source (zoom et taille suivie compris), en parts d'une
 *  source de w×h px ; `fixedSize` : rendu à taille fixe. */
export function takenBox(l: Layer, abs: number, w: number, h: number, fixedSize = false): Box {
  const [x, y, aw, ah] = takenPx(fixedSize ? { ...l, follow_size: false } : l, abs, w, h)
  return { x: x / w, y: y / h, w: aw / w, h: ah / h }
}

export interface TakenZone { id: string; name: string; shape: Layer['shape']; box: Box }

/** Zones de la source vraiment prises par les calques à l'instant `abs` de la source, comme au rendu : composition du
 *  plan s'il vaut encore (à taille fixe si le rendu a dû s'en passer), sinon celle du clip ; un calque absent à cet
 *  instant n'en prend aucune. Proportions de la source : celles du plan, sinon `ratio` (largeur / hauteur). */
export function takenZones(clip: Clip, abs: number, ratio: number): TakenZone[] {
  const plan = validPlan(clip)
  const comp = plan?.kind === 'compose' ? renderedComposition(plan) : clip.composition
  if (!comp?.layers.length) return []
  const start = plan ? plan.settings.start : clip.start
  const end = plan ? plan.settings.end : clip.end
  const size = plan && plan.source?.w > 0 && plan.source.h > 0 ? plan.source : { w: 1080 * (ratio > 0 ? ratio : 16 / 9), h: 1080 }
  const out: TakenZone[] = []
  for (const l of comp.layers) {
    const fx = effectAt(l, abs - start, end - start)
    if (!fx || fx.alpha <= 0) continue
    out.push({ id: l.id, name: l.name, shape: l.shape, box: takenBox(l, abs, size.w, size.h) })
  }
  return out
}

/** Réglages de cadrage du clip, absents à null. */
export function frameSettings(clip: Clip): FrameSettings {
  return {
    start: clip.start, end: clip.end, layout: clip.layout ?? null, crop_x: clip.crop_x ?? null, target: clip.target ?? null,
    composition: clip.composition ?? null, derush: clip.derush ?? null, cuts: clip.cuts ?? null,
  }
}

/** Égalité profonde où un champ absent vaut null. */
function sameValue(a: unknown, b: unknown): boolean {
  if (a == null || b == null) return a == null && b == null
  if (Array.isArray(a) || Array.isArray(b)) {
    return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => sameValue(v, b[i]))
  }
  if (typeof a === 'object' && typeof b === 'object') {
    const x = a as Record<string, unknown>, y = b as Record<string, unknown>
    return [...new Set([...Object.keys(x), ...Object.keys(y)])].every(k => sameValue(x[k], y[k]))
  }
  return a === b
}

// Le serveur garde les bornes au centième (round de Python) : un brouillon local peut en avoir davantage.
const sameBound = (a: number, b: number) => Math.abs(a - b) < 0.006

/** Le plan vaut pour le clip tel qu'il est : ses huit réglages de cadrage sont ceux du rendu, et un recadrage a de quoi
 *  calculer son cadre (taille de la source, plans). */
export function isPlanValid(clip: Clip, plan: FramePlan | null | undefined): plan is FramePlan {
  if (!plan?.settings) return false
  if (plan.kind === 'crop' && !(plan.source?.w > 0 && plan.source.h > 0 && plan.shots?.length)) return false
  const now = frameSettings(clip), then = plan.settings
  return FRAME_SETTINGS.every(k => k === 'start' || k === 'end'
    ? then[k] != null && sameBound(now[k], then[k])
    : sameValue(now[k], then[k]))
}

/** Plan du clip s'il vaut encore, sinon null. */
export const validPlan = (clip: Clip): FramePlan | null => isPlanValid(clip, clip.frame_plan) ? clip.frame_plan : null

/** Image 9:16 du rendu d'après le plan à l'instant `abs` de la source, au format de screenFrame. */
export function planFrame(clip: Clip, plan: FramePlan, abs: number, vw: number, vh: number, W: number, H: number): Frame {
  const s = plan.settings
  const comp = plan.kind === 'compose' ? renderedComposition(plan) : null
  if (comp) return compositionFrame(comp, abs, s.start, s.end - s.start, vw, vh, W, H)
  if (plan.kind === 'whole') return screenFrame({ ...clip, layout: 'blur' }, abs, vw, vh, W, H)
  const box = planCropBox(plan, abs)
  if (!box) return screenFrame(clip, abs, vw, vh, W, H)
  return { background: null, video: { src: [box.x * vw, box.y * vh, box.w * vw, box.h * vh], dst: [0, 0, W, H] }, layers: [] }
}

/** Image 9:16 d'un clip : d'après son plan s'il vaut encore, sinon calculée d'après ses réglages. */
export function clipFrame(clip: Clip, abs: number, vw: number, vh: number, W: number, H: number): Frame {
  const plan = validPlan(clip)
  return plan ? planFrame(clip, plan, abs, vw, vh, W, H) : screenFrame(clip, abs, vw, vh, W, H)
}

/** Genre du panneau de la vidéo d'origine : « real » = le cadre montré est celui du rendu ; « indicative » = cadre
 *  calculé au rendu (Visage, Qui parle, Cible) sans plan valable ; « whole » = vidéo entière ; « compose » = calques,
 *  chaque écran garde son propre texte. */
export type FramePanelKind = 'real' | 'indicative' | 'whole' | 'compose'

export const FRAME_PANEL_TEXT: Record<Exclude<FramePanelKind, 'compose'>, string> = {
  real: 'Vidéo d’origine : le cadre montre ce qui sera gardé.',
  indicative: 'Vidéo d’origine : cadre calculé à la création du clip, la position montrée est indicative.',
  whole: 'Vidéo d’origine : vidéo entière, rien n’est coupé.',
}

/** Même ordre que render.frame_kind ; `ratio` = largeur / hauteur de la source. Sans cadrage, le rendu suit le
 *  visage ; Cible sans cible et Calques sans composition sont rendus au centre. */
export function framePanelKind(clip: Clip, ratio: number): FramePanelKind {
  const plan = validPlan(clip)
  if (plan) return plan.kind === 'crop' ? 'real' : plan.kind
  if (clip.layout === 'compose' && clip.composition) return 'compose'
  if (clip.layout === 'blur' || ratio < 0.75) return 'whole'
  const moves = clip.layout == null || clip.layout === 'auto' || clip.layout === 'speaker' || (clip.layout === 'track' && !!clip.target)
  return moves ? 'indicative' : 'real'
}

/** Genre et texte du panneau de la vidéo d'origine ; texte null pour les calques. */
export function framePanel(clip: Clip, ratio: number): { kind: FramePanelKind; text: string | null } {
  const kind = framePanelKind(clip, ratio)
  return { kind, text: kind === 'compose' ? null : FRAME_PANEL_TEXT[kind] }
}

/** Cadre 9:16 à montrer sur la source à l'instant `abs` : celui du plan s'il vaut encore, sinon celui des réglages
 *  (`real` faux s'il n'est qu'indicatif) ; null pour la vidéo entière et les calques. */
export function sourceCropBox(clip: Clip, abs: number, ratio: number): { box: Box; real: boolean } | null {
  const kind = framePanelKind(clip, ratio)
  if (kind === 'whole' || kind === 'compose') return null
  const plan = validPlan(clip)
  const box = plan && planCropBox(plan, abs)
  return box ? { box, real: true } : { box: cropBox(clip, ratio), real: kind === 'real' }
}

/** Écart (s) toléré entre la source et l'instant du MP4 avant de la déplacer. En lecture, la copie légère n'a qu'une
 *  image clé par seconde : des déplacements plus fréquents la feraient saccader. À l'arrêt, à l'image près. */
export const SEEK_PLAYING = 0.35, SEEK_PAUSED = 0.04

export const needsSeek = (sourceNow: number, target: number, playing: boolean): boolean =>
  Math.abs(sourceNow - target) > (playing ? SEEK_PLAYING : SEEK_PAUSED)
