// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-compose.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Clip Maker : géométrie de l'aperçu 9:16 d'un clip, commune au site et à l'app, alignée sur le rendu
// (api/src/cm/apps/clip/compose.py). Aucun dessin ici : `screenFrame` et `compositionFrame` rendent un plan d'image (zones
// source et place en pixels, fond, forme, opacité) que chaque écran dessine tel quel. Boîtes en parts 0-1.
import { cropFrac, fmtTime } from '../jobs/clip.ts'
import type { Box, Clip, Composition, Effect, Layer, Shape, TrackResult } from '../jobs/clip.ts'

export const OUT_W = 1080, OUT_H = 1920
/** Durée des effets d'entrée et de sortie (s) et course du glissé (part de la hauteur). */
export const EFFECT_S = 0.3, SLIDE_FRAC = 0.15
export const TEMPLATES_FALLBACK = [
  { id: 'plein', label: 'Plein cadre' }, { id: 'facecam_haut', label: 'Tête en haut, jeu en bas' },
  { id: 'facecam_bas', label: 'Jeu en haut, tête en bas' }, { id: 'incrustation', label: 'Tête en incrustation' },
  { id: 'duo', label: 'Deux personnes haut / bas' }, { id: 'flou_centre', label: 'Fond flou, vidéo au centre' },
]
export const SHAPES: [Shape, string][] = [['rect', 'Carré'], ['round', 'Arrondi'], ['circle', 'Rond']]
export const EFFECTS: [Effect, string][] = [['cut', 'Net'], ['fade', 'Fondu'], ['slide', 'Glissé'], ['pop', 'Rebond']]
export const BGS: [Composition['background']['type'], string][] = [['blur', 'Flou'], ['fill', 'Image'], ['color', 'Couleur']]

export const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi)
export const r3 = (v: number) => Math.round(v * 1000) / 1000

/** Point suivi interpolé à l'instant t : [t, cx, cy, (w, h)] (constant avant et après). */
export function trackAt(points: number[][], t: number): number[] | null {
  if (!points.length) return null
  if (t <= points[0][0]) return points[0]
  for (let i = 1; i < points.length; i++) {
    const b = points[i]
    if (t < b[0]) {
      const a = points[i - 1]
      const k = b[0] > a[0] ? (t - a[0]) / (b[0] - a[0]) : 0
      return a.map((v, j) => j === 0 ? t : v + ((b[j] ?? v) - v) * k)
    }
  }
  return points.at(-1) ?? null
}

/** Centre suivi à l'instant absolu t. */
export function trackCenter(points: number[][], t: number): [number, number] | null {
  const v = trackAt(points, t)
  return v ? [v[1], v[2]] : null
}

/** Facteur de taille suivie (compose.follow_scale) : √(w·h(t) / w·h(track.t)), borné à [0,25 ; 4]. */
export function followScale(l: Layer, t: number): number {
  const pts = l.track?.points || []
  if (!l.track || !l.follow_size || !pts.length || pts[0].length < 5) return 1
  const now = trackAt(pts, t), ref = trackAt(pts, l.track.t)
  if (!now || !ref || !(ref[3] > 0) || !(ref[4] > 0)) return 1
  return clamp(Math.sqrt((now[3] * now[4]) / (ref[3] * ref[4])), 0.25, 4)
}

/** x, y, largeur, hauteur en pixels. */
export type Rect = [number, number, number, number]

/** Zone prise dans la source, en pixels (compose.taken_area) : « cover » à la forme de la place, puis zoom et taille
 *  suivie, gardée dans l'image, centrée sur le point suivi (sinon sur la zone src). */
export function takenPx(l: Layer, t: number, sw: number, sh: number): Rect {
  let cw = l.src.w * sw, ch = l.src.h * sh
  const a = (l.dst.w * OUT_W) / (l.dst.h * OUT_H)
  if (cw / ch > a) cw = ch * a; else ch = cw / a
  const k = followScale(l, t) / clamp(l.zoom || 1, 0.5, 4)
  let aw = cw * k, ah = ch * k
  if (aw > sw) { ah *= sw / aw; aw = sw }
  if (ah > sh) { aw *= sh / ah; ah = sh }
  const p = l.track?.points?.length ? trackAt(l.track.points, t) : null
  const cx = p ? p[1] * sw : (l.src.x + l.src.w / 2) * sw
  const cy = p ? p[2] * sh : (l.src.y + l.src.h / 2) * sh
  return [clamp(cx - aw / 2, 0, sw - aw), clamp(cy - ah / 2, 0, sh - ah), aw, ah]
}

/** Zone de la source à l'instant t (suivie : même taille, centrée sur le point suivi). */
export function srcAt(l: Layer, t: number): Box {
  const c = l.track?.points?.length ? trackCenter(l.track.points, t) : null
  if (!c) return l.src
  return { ...l.src, x: clamp(c[0] - l.src.w / 2, 0, 1 - l.src.w), y: clamp(c[1] - l.src.h / 2, 0, 1 - l.src.h) }
}

/** Fenêtre d'affichage (s depuis le début du moment), comme compose._window. */
export function windowOf(l: Layer, dur: number): [number, number] {
  const a = l.start == null ? 0 : clamp(l.start, 0, dur)
  const b = l.end == null ? dur : clamp(l.end, 0, dur)
  return b > a ? [a, b] : [0, dur]
}

/** Opacité, échelle et décalage vertical (part de la hauteur) d'un calque à l'instant rel du moment ; null = caché. */
export function effectAt(l: Layer, rel: number, dur: number): { alpha: number; scale: number; dy: number } | null {
  const [a, b] = windowOf(l, dur)
  if (rel < a || rel > b) return null
  const e = EFFECT_S
  let alpha = 1, scale = 1, dy = 0
  if (l.enter === 'fade') alpha *= clamp((rel - a) / e, 0, 1)
  if (l.exit === 'fade') alpha *= clamp((b - rel) / e, 0, 1)
  if (l.enter === 'pop') {
    const u = rel - a
    scale *= u < e * 0.65 ? 0.6 + 0.48 * u / (e * 0.65) : u < e ? 1.08 - 0.08 * (u - e * 0.65) / (e * 0.35) : 1
  }
  if (l.exit === 'pop' && rel > b - 0.2) scale *= Math.max(0.6, 1 - 0.4 * (rel - (b - 0.2)) / 0.2)
  if (l.enter === 'slide') dy += SLIDE_FRAC * (1 - clamp((rel - a) / e, 0, 1))
  if (l.exit === 'slide') dy += SLIDE_FRAC * clamp((rel - (b - e)) / e, 0, 1)
  return { alpha, scale, dy }
}

/** Largeur / hauteur (en parts de la source) d'une zone prise qui a la forme de sa place `dst` sur l'image 9:16. */
export function srcAspect(dst: Box, ratio: number): number {
  return (dst.w * OUT_W) / (dst.h * OUT_H) / ratio
}

/** Zone prise remise à la forme de sa place (même centre, même largeur si possible), gardée dans l'image. */
export function fitSrc(src: Box, dst: Box, ratio: number): Box {
  const a = srcAspect(dst, ratio)
  let w = src.w, h = w / a
  if (h > 1) { h = 1; w = h * a }
  if (w > 1) { w = 1; h = w / a }
  const cx = src.x + src.w / 2, cy = src.y + src.h / 2
  return { x: r3(clamp(cx - w / 2, 0, 1 - w)), y: r3(clamp(cy - h / 2, 0, 1 - h)), w: r3(w), h: r3(h) }
}

/** Calque neuf : zone `src` de la source, posée au milieu de l'image verticale à la même forme. */
export function newLayer(src: Box, ratio: number, n: number, id = 'l' + Date.now().toString(36)): Layer {
  const aspectPx = src.w * ratio / src.h
  let w = 0.6, h = w * OUT_W / aspectPx / OUT_H
  if (h > 0.6) { h = 0.6; w = h * OUT_H * aspectPx / OUT_W }
  return {
    id, name: `Calque ${n}`, src, dst: { x: r3((1 - w) / 2), y: r3((1 - h) / 2), w: r3(w), h: r3(h) },
    shape: 'round', border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut',
  }
}

/** Phrases rendues par `trackPatch` (l'app les traduit par leur modèle). */
export const TRACK_NOTE = {
  window: 'Élément suivi, visible de {from} à {to} : le calque n’apparaît que là.',
  windowQuality: 'Élément suivi (fiabilité {quality} %), visible de {from} à {to} : le calque n’apparaît que là.',
  whole: 'Élément suivi sur tout le moment.',
  wholeQuality: 'Élément suivi sur tout le moment (fiabilité {quality} %).',
} as const
const fillNote = (s: string, vars: Record<string, string | number>) => s.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)

/** Résultat d'un suivi appliqué à un calque : zone suivie, et si l'élément ne passe qu'un moment, calque montré
 *  seulement là (rebond à l'entrée, fondu à la sortie). Rend la modification et la phrase pour l'utilisateur. */
export function trackPatch(l: Layer, r: TrackResult, at: number, box: Box, clip: { start: number; end: number }): [Partial<Layer>, string] {
  const dur = clip.end - clip.start
  const patch: Partial<Layer> = { track: { t: Math.round(at * 100) / 100, points: r.points, quality: r.quality, method: r.method }, src: box,
    follow_size: l.follow_size ?? (r.points[0]?.length >= 5) }
  const quality = r.quality != null ? Math.round(r.quality * 100) : null
  if (r.window && l.start == null && l.end == null && r.window[1] - r.window[0] < dur - 0.5) {
    Object.assign(patch, { start: Math.round((r.window[0] - clip.start) * 100) / 100, end: Math.round((r.window[1] - clip.start) * 100) / 100,
      enter: l.enter === 'cut' ? 'pop' : l.enter, exit: l.exit === 'cut' ? 'fade' : l.exit })
    const vars = { quality: quality ?? '', from: fmtTime(r.window[0] - clip.start, true), to: fmtTime(r.window[1] - clip.start, true) }
    return [patch, fillNote(quality == null ? TRACK_NOTE.window : TRACK_NOTE.windowQuality, vars)]
  }
  return [patch, quality == null ? TRACK_NOTE.whole : fillNote(TRACK_NOTE.wholeQuality, { quality })]
}

/** Plus petit côté d'un tracé (part du cadre) : en dessous, le geste est pris pour un simple toucher. */
export const MIN_DRAW = 0.03

/** Calque tracé à main levée : zone prise = rectangle englobant, contour gardé (en parts de la place). */
export function lassoLayer(pts: [number, number][], ratio: number, n: number, id?: string): Layer | null {
  if (pts.length < 6) return null
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1])
  const x0 = Math.min(...xs), y0 = Math.min(...ys), x1 = Math.max(...xs), y1 = Math.max(...ys)
  if (x1 - x0 < MIN_DRAW || y1 - y0 < MIN_DRAW) return null
  const src = { x: r3(x0), y: r3(y0), w: r3(x1 - x0), h: r3(y1 - y0) }
  const step = Math.max(1, Math.ceil(pts.length / 120))
  const path = pts.filter((_, i) => i % step === 0).map(([x, y]) => [r3((x - x0) / (x1 - x0)), r3((y - y0) / (y1 - y0))] as [number, number])
  return { ...newLayer(src, ratio, n, id), name: `Détourage ${n}`, shape: 'free', path, border: false }
}

/** Centre horizontal du cadre 9:16 d'un clip sans calques (part de la largeur de la source). */
export function centerX(clip: Pick<Clip, 'layout' | 'crop_x' | 'target'> | null | undefined): number {
  if (!clip) return 0.5
  if (clip.layout === 'fixed') return clip.crop_x ?? 0.5
  if (clip.layout === 'track' && clip.target) return clip.target.x
  return clip.layout === 'left' ? 0.3 : clip.layout === 'right' ? 0.7 : 0.5
}

/** Cadre 9:16 gardé dans une source de rapport `ratio` (largeur / hauteur), toute la hauteur. */
export function cropBox(clip: Pick<Clip, 'layout' | 'crop_x' | 'target'> | null | undefined, ratio: number): Box {
  const frac = cropFrac(ratio)
  const cx = clamp(centerX(clip), frac / 2, 1 - frac / 2)
  return { x: cx - frac / 2, y: 0, w: frac, h: 1 }
}

export type FrameBackground =
  | { kind: 'color'; color: string }
  /** Source entière agrandie derrière ; blur 0 = nette. */
  | { kind: 'video'; src: Rect; dst: Rect; blur: number; brightness: number }
/** Calque prêt à dessiner : `dst` est la place finale (échelle et glissé compris) ; `scale` et `dy` (px) disent
 *  l'effet qui y est appliqué. `path` : contour de la forme libre en parts de `dst` (null : ellipse pour « free »). */
export interface FrameLayer {
  id: string; src: Rect; dst: Rect; alpha: number; scale: number; dy: number
  shape: Shape; path: [number, number][] | null; radius: number; border: string | null; borderWidth: number
}
/** Plan d'une image de l'aperçu, sur fond noir : fond, vidéo principale (sans calques), puis calques dans l'ordre. */
export interface Frame { background: FrameBackground | null; video: { src: Rect; dst: Rect } | null; layers: FrameLayer[] }

/** Rayon de la forme « round » pour une place de w×h px. */
export const roundRadius = (w: number, h: number) => Math.max(2, Math.min(w, h) * 0.08)

/** Tracé du bord : à l'intérieur de la place (sauf forme libre, tracée sur son contour). */
export function borderShape(l: FrameLayer): { rect: Rect; radius: number } {
  const [x, y, w, h] = l.dst
  if (l.shape === 'free') return { rect: l.dst, radius: l.radius }
  const bw = l.borderWidth
  const rect: Rect = [x + bw / 2, y + bw / 2, w - bw, h - bw]
  return { rect, radius: l.shape === 'round' ? roundRadius(rect[2], rect[3]) : 0 }
}

const BG_BLUR = { blur: 10, brightness: 0.93 }
const SCREEN_BLUR = { blur: 12, brightness: 0.8 }
const BORDER_PX = 6

/** Image d'une composition à l'instant absolu `abs`, sur un écran W×H, source vw×vh : même image que le rendu. */
export function compositionFrame(comp: Composition, abs: number, clipStart: number, dur: number,
                                 vw: number, vh: number, W: number, H: number): Frame {
  const bg = comp.background || { type: 'blur', color: '#000000' }
  let background: FrameBackground
  if (bg.type === 'color') background = { kind: 'color', color: bg.color || '#000' }
  else {
    const k = Math.max(W / vw, H / vh)
    const look = bg.type === 'blur' ? BG_BLUR : { blur: 0, brightness: 1 }
    background = { kind: 'video', src: [0, 0, vw, vh], dst: [(W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k], ...look }
  }
  const rel = abs - clipStart
  const layers: FrameLayer[] = []
  for (const l of comp.layers) {
    const fx = effectAt(l, rel, dur)
    if (!fx || fx.alpha <= 0) continue
    let dw = l.dst.w * W, dh = l.dst.h * H
    let dx = l.dst.x * W, dy = l.dst.y * H
    if (fx.scale !== 1) { const cx = dx + dw / 2, cy = dy + dh / 2; dw *= fx.scale; dh *= fx.scale; dx = cx - dw / 2; dy = cy - dh / 2 }
    dy += fx.dy * H
    layers.push({
      id: l.id, src: takenPx(l, abs, vw, vh), dst: [dx, dy, dw, dh], alpha: fx.alpha, scale: fx.scale, dy: fx.dy * H,
      shape: l.shape, path: l.shape === 'free' && l.path && l.path.length >= 3 ? l.path : null,
      radius: l.shape === 'round' ? roundRadius(dw, dh) : 0,
      border: l.border ? (l.border_color || '#fff') : null, borderWidth: l.border ? BORDER_PX * W / OUT_W : 0,
    })
  }
  return { background, video: null, layers }
}

/** Aperçu 9:16 d'un clip à l'instant `abs` : calques, vidéo entière sur fond flou (« Flou » ou source verticale),
 *  sinon cadre 9:16 plein écran. */
export function screenFrame(clip: Clip, abs: number, vw: number, vh: number, W: number, H: number): Frame {
  if (clip.layout === 'compose' && clip.composition) {
    return compositionFrame(clip.composition, abs, clip.start, clip.end - clip.start, vw, vh, W, H)
  }
  const ratio = vw / vh
  if (clip.layout === 'blur' || ratio < 0.75) {
    const h = W / ratio
    return {
      background: { kind: 'video', src: [0, 0, vw, vh], dst: [-H * 0.4, 0, H * ratio, H], ...SCREEN_BLUR },
      video: { src: [0, 0, vw, vh], dst: [0, (H - h) / 2, W, h] },
      layers: [],
    }
  }
  const b = cropBox(clip, ratio)
  return { background: null, video: { src: [b.x * vw, 0, b.w * vw, vh], dst: [0, 0, W, H] }, layers: [] }
}

/** Le plus petit côté d'un cadre agrandi par son coin (part du cadre). */
export const MIN_BOX = 0.04

/** Cadre déplacé de (dx, dy), gardé dans l'image. */
export function moveBox(b0: Box, dx: number, dy: number): Box {
  return { ...b0, x: r3(clamp(b0.x + dx, 0, 1 - b0.w)), y: r3(clamp(b0.y + dy, 0, 1 - b0.h)) }
}

/** Cadre agrandi par son coin bas droit, gardé dans l'image ; `aspect` (largeur / hauteur en parts) : la zone prise
 *  garde la forme de sa place, ce qu'on voit est ce qui sort. */
export function resizeBox(b0: Box, dx: number, dy: number, aspect?: number): Box {
  if (aspect) {
    let w = Math.max(b0.w + dx, (b0.h + dy) * aspect, MIN_BOX)
    w = Math.min(w, 1 - b0.x, (1 - b0.y) * aspect)
    return { ...b0, w: r3(w), h: r3(w / aspect) }
  }
  return { ...b0, w: r3(clamp(b0.w + dx, MIN_BOX, 1 - b0.x)), h: r3(clamp(b0.h + dy, MIN_BOX, 1 - b0.y)) }
}

/** Cadre tracé d'un point à l'autre, dans n'importe quel sens, gardé dans l'image. */
export function drawBox(x0: number, y0: number, x1: number, y1: number): Box {
  const [ax, bx] = [clamp(Math.min(x0, x1), 0, 1), clamp(Math.max(x0, x1), 0, 1)]
  const [ay, by] = [clamp(Math.min(y0, y1), 0, 1), clamp(Math.max(y0, y1), 0, 1)]
  return { x: r3(ax), y: r3(ay), w: r3(bx - ax), h: r3(by - ay) }
}

/** Cadre assez grand pour devenir un calque. */
export const boxDrawn = (b: Box) => b.w > MIN_DRAW && b.h > MIN_DRAW
