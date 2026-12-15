// Pilotage de l'aperçu 9:16 du studio, sans interface : messages échangés avec la page de la WebView (page.ts), choix
// du moteur d'aperçu, place de la vidéo et textes posés par-dessus.
import { captionAt, type Box, type Clip, type FramePlan, type Style, type Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { cropBox } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { planCropBox, validPlan } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import { HOOK_SECONDS, LOCKED, captionGroupSize } from '../../../../core/apps/clip/editor/clip-editor.ts'
import type { Placement, PreviewFrame, PreviewMode } from '../contracts'

/** Messages envoyés à la page. `src` : adresse relative au domaine de l'API (base de la page). `plan` : plan de cadrage
 *  rendu que l'image doit suivre, déjà reconnu valable pour `clip`, sinon null ; `muted` : vidéo sans son. */
export type PageCommand =
  | { type: 'load'; src: string }
  | { type: 'state'; clip: Clip; mode: PreviewMode; plan: FramePlan | null; muted: boolean; t?: number }
  | { type: 'play' }
  | { type: 'pause' }
  | { type: 'seek'; t: number }

/** État de lecture renvoyé par la page ; `image` (mode source) : place de l'image en parts de l'aperçu. */
export interface PageReport {
  t: number; duration: number; playing: boolean; ready: boolean; error: string | null; fps?: number; image?: Box
}

/** Écart minimal entre deux messages de même nature, dans les deux sens (10 par seconde au plus). */
export const MESSAGE_MIN_MS = 100
/** Rapport largeur / hauteur supposé tant que la vidéo n'a pas donné le sien. */
export const DEFAULT_RATIO = 16 / 9

/** Le plan ne voyage que dans `plan` : celui du clip est retiré du message. */
export function stateMessage(clip: Clip, mode: PreviewMode, plan: FramePlan | null, muted: boolean, t?: number): PageCommand {
  const c = { ...clip, frame_plan: null }
  return t == null ? { type: 'state', clip: c, mode, plan, muted } : { type: 'state', clip: c, mode, plan, muted, t }
}

/** Plan que l'aperçu suit : absent, celui du clip s'il vaut encore ; null, aucun (image d'après les réglages) ; sinon
 *  celui donné. */
export const resolvePlan = (clip: Clip, plan: FramePlan | null | undefined): FramePlan | null =>
  plan === undefined ? validPlan(clip) : plan

export const loadMessage = (src: string): PageCommand => ({ type: 'load', src })

// Le JSON est collé dans du code évalué : `<` (fin de balise script), U+2028 et U+2029 (fins de ligne pour les moteurs
// JS anciens) sont écrits en échappement.
const safeJson = (v: unknown): string => JSON.stringify(v)
  .replaceAll('<', '\\u003c').replaceAll('\u2028', '\\u2028').replaceAll('\u2029', '\\u2029')

/** Code à passer à `injectJavaScript` pour remettre un message à la page. */
export const injectScript = (msg: PageCommand): string => `window.__cm&&window.__cm(${safeJson(msg)});true;`

/** Code qui pose (ou efface) un cookie dans la page. */
export const cookieScript = (cookie: string): string => `document.cookie=${safeJson(cookie)};true;`

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isBox = (v: unknown): v is Box => {
  const b = v as Box | null
  return !!b && typeof b === 'object' && finite(b.x) && finite(b.y) && finite(b.w) && finite(b.h)
}

/** Message de la page ; null s'il est illisible ou incomplet. */
export function parsePageMessage(raw: unknown): PageReport | null {
  if (typeof raw !== 'string') return null
  let m: Record<string, unknown>
  try { m = JSON.parse(raw) } catch { return null }
  if (!m || typeof m !== 'object') return null
  if (!finite(m.t) || !finite(m.duration) || typeof m.playing !== 'boolean' || typeof m.ready !== 'boolean') return null
  if (m.error != null && typeof m.error !== 'string') return null
  const out: PageReport = { t: m.t, duration: m.duration, playing: m.playing, ready: m.ready, error: (m.error as string | null) ?? null }
  if (finite(m.fps)) out.fps = m.fps
  if (isBox(m.image)) out.image = { x: m.image.x, y: m.image.y, w: m.image.w, h: m.image.h }
  return out
}

/** Aperçu dessiné par la WebView, sinon aperçu simplifié (module natif absent : web de démo, build sans react-native-webview). */
export const previewEngine = (hasWebView: boolean, os: string): 'webview' | 'fallback' =>
  hasWebView && os !== 'web' ? 'webview' : 'fallback'

export interface Timer { now(): number; set(fn: () => void, ms: number): unknown; clear(handle: unknown): void }
export interface Throttle<T> { push(v: T): void; flush(): void; cancel(): void }

/** Envoie la dernière valeur poussée, au plus une fois toutes les `minMs` ms ; aucune valeur n'est perdue en fin de rafale. */
export function throttle<T>(send: (v: T) => void, minMs: number, timer: Timer): Throttle<T> {
  let last = -Infinity
  let pending: { v: T } | null = null
  let handle: unknown = null
  const flush = () => {
    if (handle != null) { timer.clear(handle); handle = null }
    if (!pending) return
    const { v } = pending
    pending = null
    last = timer.now()
    send(v)
  }
  return {
    push(v) {
      pending = { v }
      if (handle != null) return
      const wait = last + minMs - timer.now()
      if (wait <= 0) flush(); else handle = timer.set(flush, wait)
    },
    flush,
    cancel() {
      if (handle != null) timer.clear(handle)
      handle = null
      pending = null
    },
  }
}

export interface PlaybackGate {
  readonly playing: boolean
  /** Lecture demandée (play) ou non (pause, fin du clip, chargement sans reprise). */
  want(v: boolean): void
  /** Déplacement : hors lecture, la lecture n'est plus demandée. */
  seek(): void
  /** Événement de lecture du lecteur ; `stop` : lecture que personne n'a demandée, à remettre en pause. */
  change(isPlaying: boolean): { playing: boolean; stop: boolean }
}

/** État de lecture rapporté par l'aperçu simplifié : vrai seulement si la lecture a été demandée. Sur le web, le
 *  changement de source lance la lecture et son événement « play » peut arriver après la pause qui le suit. */
export function playbackGate(): PlaybackGate {
  let wanted = false
  let playing = false
  return {
    get playing() { return playing },
    want(v) { wanted = v; if (!v) playing = false },
    seek() { if (!playing) wanted = false },
    change(isPlaying) {
      playing = isPlaying && wanted
      return { playing, stop: isPlaying && !wanted }
    },
  }
}

/** Image entière d'une source de rapport `ratio` dans W×H, sans la couper. */
export function containRect(ratio: number, W: number, H: number): Box {
  const r = ratio > 0 ? ratio : DEFAULT_RATIO
  const w = W / H > r ? H * r : W
  const h = w / r
  return { x: (W - w) / 2, y: (H - h) / 2, w, h }
}

/** Place de la vidéo de l'aperçu simplifié dans une boîte W×H (débordement coupé) : source entière (mode source, flou,
 *  source verticale, plan « vidéo entière »), sinon agrandie et décalée pour montrer le cadre 9:16 : celui du plan à
 *  l'instant `abs` de la source quand il y en a un, sinon celui du clip. Les calques n'y sont pas dessinés. */
export function fallbackVideoRect(clip: Clip, ratio: number, mode: PreviewMode, W: number, H: number,
                                  plan: FramePlan | null = null, abs = clip.start): Box {
  const r = ratio > 0 ? ratio : DEFAULT_RATIO
  if (mode === 'source' || clip.layout === 'blur' || r < 0.75 || plan?.kind === 'whole') return containRect(r, W, H)
  const box = plan ? planCropBox(plan, abs) : null
  if (box) {
    const h = H / box.h, w = h * r
    return { x: -box.x * w, y: -box.y * h, w, h }
  }
  const w = H * r
  return { x: -cropBox(clip, r).x * w, y: 0, w, h: H }
}

/** Taille de l'aperçu et place de l'image (points) ; `image` : celle donnée par la page en parts, sinon calculée. */
export function previewFrame(mode: PreviewMode, width: number, height: number, ratio: number, image: Box | null): PreviewFrame {
  if (mode === 'clip') return { width, height, image: { x: 0, y: 0, w: width, h: height } }
  const b = image ? { x: image.x * width, y: image.y * height, w: image.w * width, h: image.h * height } : containRect(ratio, width, height)
  return { width, height, image: b }
}

/** Rapport largeur / hauteur de la boîte de l'aperçu : 9:16 en mode clip, celui de la source (au moins 9:16) sinon. */
export const previewAspect = (mode: PreviewMode, ratio: number): number =>
  mode === 'clip' ? 9 / 16 : Math.max(ratio > 0 ? ratio : DEFAULT_RATIO, 9 / 16)

export interface OverlayContent {
  hook: string | null; hookTop: number
  caption: { words: string[]; active: number } | null; style: Style; subBottom: number; side: number
  locked: 'todo' | 'running' | null
}

/** Textes posés sur l'aperçu à l'instant t : accroche des premières secondes, sous-titres du groupe de mots prononcé
 *  (en majuscules sauf style sobre), emplacement, voile d'un clip validé. */
export function overlayContent(clip: Clip, words: Word[], t: number, placement: Placement): OverlayContent {
  const inClip = t >= clip.start - 0.05 && t <= clip.end + 0.05
  const style = clip.style || 'karaoke'
  const cap = inClip ? captionAt(words, t, captionGroupSize(style)) : null
  return {
    hook: inClip && clip.hook && t - clip.start < HOOK_SECONDS ? clip.hook : null,
    hookTop: clip.hook_top ?? placement.hook_top,
    caption: cap ? { words: style === 'sobre' ? cap.text : cap.text.map(w => w.toUpperCase()), active: cap.active } : null,
    style,
    subBottom: clip.sub_bottom ?? placement.sub_bottom,
    side: placement.sub_side,
    locked: LOCKED.has(clip.status) ? clip.status as 'todo' | 'running' : null,
  }
}
