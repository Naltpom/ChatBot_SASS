// Onglet Montage : points touchés sur l'image de l'aperçu ramenés en parts 0-1 (`frame.image`), et modifications de la
// composition que produisent les gestes et les boutons du panneau. Sans interface.
import { clamp, fitSrc, newLayer, srcAt } from '../../../../core/apps/clip/editor/clip-compose.ts'
import type { Box, Candidate, Clip, Composition, Layer } from '../../../../core/apps/clip/jobs/clip.ts'

/** Taille à l'écran (points) de l'image de la vidéo dans l'aperçu. */
export interface Area { w: number; h: number }

export const MAX_LAYERS = 6
/** Taille de la cible posée d'un toucher (parts de l'image), comme sur le site. */
export const TARGET_SIZE = { w: 0.18, h: 0.3 }
export const EMPTY_COMPOSITION: Composition = { template: 'custom', background: { type: 'blur', color: '#000000' }, layers: [] }

/** Point touché (points, relatif à l'image) en parts de l'image, gardé dedans. */
export function toFrac(x: number, y: number, area: Area): [number, number] {
  return [area.w > 0 ? clamp(x / area.w, 0, 1) : 0, area.h > 0 ? clamp(y / area.h, 0, 1) : 0]
}

/** Déplacement du doigt (points) en parts de l'image. */
export function deltaFrac(dx: number, dy: number, area: Area): [number, number] {
  return [area.w > 0 ? dx / area.w : 0, area.h > 0 ? dy / area.h : 0]
}

/** Cadre en parts → position et taille en points dans l'image. */
export function boxPx(b: Box, area: Area): { left: number; top: number; width: number; height: number } {
  return { left: b.x * area.w, top: b.y * area.h, width: b.w * area.w, height: b.h * area.h }
}

/** Centre du cadre fixe sous le doigt, au millième. */
export const cropXAt = (fx: number) => Math.round(clamp(fx, 0, 1) * 1000) / 1000

/** Cible touchée à l'instant t (s, au centième). */
export function targetAt(t: number, fx: number, fy: number): NonNullable<Clip['target']> {
  return { t: Math.round(t * 100) / 100, x: clamp(fx, 0, 1), y: clamp(fy, 0, 1), ...TARGET_SIZE }
}

/** Instant « ici » d'un calque : temps depuis le début du moment, au dixième, dans le moment. */
export function relNow(t: number, clip: Pick<Clip, 'start' | 'end'>): number {
  return Math.round(clamp(t - clip.start, 0, clip.end - clip.start) * 10) / 10
}

/** Zone source déplacée sur l'image à l'instant t : un calque suivi garde son suivi, décalé comme le centre de la zone. */
export function movedSrc(l: Layer, box: Box, t: number): Layer {
  if (!l.track) return { ...l, src: box }
  const cur = srcAt(l, t)
  const dx = box.x + box.w / 2 - (cur.x + cur.w / 2), dy = box.y + box.h / 2 - (cur.y + cur.h / 2)
  return { ...l, src: { ...box }, track: { ...l.track, points: l.track.points.map(p => [p[0], p[1] + dx, p[2] + dy, ...p.slice(3)]) } }
}

/** Place changée sur l'image verticale : la zone prise reprend la forme de la place, sauf si elle est suivie. */
export function placedDst(l: Layer, box: Box, ratio: number): Layer {
  return { ...l, dst: box, src: l.track ? l.src : fitSrc(l.src, box, ratio) }
}

export function patchLayer(comp: Composition, id: string, patch: Partial<Layer>): Composition {
  return { ...comp, layers: comp.layers.map(l => l.id === id ? { ...l, ...patch } : l) }
}

export function replaceLayer(comp: Composition, next: Layer): Composition {
  return { ...comp, layers: comp.layers.map(l => l.id === next.id ? next : l) }
}

export function addLayer(comp: Composition | null | undefined, l: Layer): Composition {
  const base = comp || EMPTY_COMPOSITION
  return { ...base, layers: [...base.layers, l] }
}

export function removeLayer(comp: Composition, id: string): Composition {
  return { ...comp, layers: comp.layers.filter(l => l.id !== id) }
}

/** Calque monté (d = 1, passe devant) ou descendu (d = -1) d'un cran ; null en bout de pile. */
export function shiftLayer(comp: Composition, id: string, d: -1 | 1): Composition | null {
  const i = comp.layers.findIndex(l => l.id === id), j = i + d
  if (i < 0 || j < 0 || j >= comp.layers.length) return null
  const ls = [...comp.layers];[ls[i], ls[j]] = [ls[j], ls[i]]
  return { ...comp, layers: ls }
}

/** Élément repéré devenu calque : rond et bordé pour un visage, arrondi sinon. */
export function candidateLayer(c: Candidate, ratio: number, n: number, id?: string): Layer {
  const face = c.kind === 'face'
  return { ...newLayer(c.box, ratio, n, id), name: c.label, shape: face ? 'circle' : 'round', border: face }
}

/** Fenêtre d'affichage tapée dans un champ (« 2,5 ») ; null si ce n'est pas un nombre. */
export function parseSeconds(text: string, dur: number): number | null {
  const v = Number(text.trim().replace(',', '.'))
  if (!text.trim() || !isFinite(v)) return null
  return Math.round(clamp(v, 0, dur) * 10) / 10
}

/** Composition qui peut recevoir le résultat d'un appel parti du clip `clipId` (et visant le calque `layerId`) : null si le clip
 * affiché a changé entre-temps ou n'a plus ce calque, les ids de calque se répétant d'un clip à l'autre. */
export function resultTarget(shown: Pick<Clip, 'id' | 'composition'>, clipId: string, layerId?: string): Composition | null {
  if (shown.id !== clipId) return null
  const comp = shown.composition || EMPTY_COMPOSITION
  if (layerId != null && !comp.layers.some(l => l.id === layerId)) return null
  return comp
}
