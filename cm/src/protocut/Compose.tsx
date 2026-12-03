// Proto Cut : mise en page par calques d'un moment (cadrage « compose », rendu par api/src/protocut/compose.py).
// - drawComposition : même image que le rendu ffmpeg, dessinée en direct sur l'aperçu 9:16 (fond, calques empilés,
//   formes, bords, suivi, effets d'entrée et de sortie).
// - BoxEditor : zones déplaçables (milieu) et redimensionnables (coin), sur la source (zone prise) ou sur l'aperçu (place).
// - ComposePanel : modèles, montage proposé par l'IA, liste des calques (ordre = empilement), forme, bord, suivi,
//   fenêtre d'affichage et effets.
import { useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react'
import { Icon, Msg, Seg } from '../components/ui'
import { errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Box, Clip, Composition, Effect, Layer, Shape } from './api'
import { fmtTime } from './logic'

export const OUT_W = 1080, OUT_H = 1920
const EFFECT_S = 0.3, SLIDE_FRAC = 0.15
export const TEMPLATES_FALLBACK = [
  { id: 'plein', label: 'Plein cadre' }, { id: 'facecam_haut', label: 'Tête en haut, jeu en bas' },
  { id: 'facecam_bas', label: 'Jeu en haut, tête en bas' }, { id: 'incrustation', label: 'Tête en incrustation' },
  { id: 'duo', label: 'Deux personnes haut / bas' }, { id: 'flou_centre', label: 'Fond flou, vidéo au centre' },
]
const SHAPES: [Shape, string][] = [['rect', 'Carré'], ['round', 'Arrondi'], ['circle', 'Rond']]
const EFFECTS: [Effect, string][] = [['cut', 'Net'], ['fade', 'Fondu'], ['slide', 'Glissé'], ['pop', 'Rebond']]
const BGS: [Composition['background']['type'], string][] = [['blur', 'Flou'], ['fill', 'Image'], ['color', 'Couleur']]

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi)
const r3 = (v: number) => Math.round(v * 1000) / 1000

/** Centre suivi à l'instant absolu t (interpolation linéaire des points ; constant avant et après). */
export function trackCenter(points: number[][], t: number): [number, number] | null {
  const v = trackAt(points, t)
  return v ? [v[1], v[2]] : null
}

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
  return points[points.length - 1]
}

/** Facteur de taille suivie (compose.follow_scale) : √(w·h(t) / w·h(track.t)), borné à [0,25 ; 4]. */
export function followScale(l: Layer, t: number): number {
  const pts = l.track?.points || []
  if (!l.follow_size || !pts.length || pts[0].length < 5) return 1
  const now = trackAt(pts, t), ref = trackAt(pts, l.track!.t)
  if (!now || !ref || !(ref[3] > 0) || !(ref[4] > 0)) return 1
  return clamp(Math.sqrt((now[3] * now[4]) / (ref[3] * ref[4])), 0.25, 4)
}

/** Zone prise dans la source, en pixels (compose.taken_area) : « cover » à la forme de la place, puis zoom et taille
 *  suivie, gardée dans l'image, centrée sur le point suivi (sinon sur la zone src). */
export function takenPx(l: Layer, t: number, sw: number, sh: number): [number, number, number, number] {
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

function shapePath(ctx: CanvasRenderingContext2D, shape: Shape, x: number, y: number, w: number, h: number, path?: [number, number][]) {
  ctx.beginPath()
  if (shape === 'free' && path && path.length >= 3) {
    path.forEach(([px, py], i) => i ? ctx.lineTo(x + px * w, y + py * h) : ctx.moveTo(x + px * w, y + py * h))
    ctx.closePath()
  } else if (shape === 'circle' || shape === 'free') ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2)
  else if (shape === 'round') ctx.roundRect(x, y, w, h, Math.max(2, Math.min(w, h) * 0.08))
  else ctx.rect(x, y, w, h)
}

/** Dessine la composition sur un canvas 9:16 (W×H) : fond puis calques, comme le rendu. */
export function drawComposition(ctx: CanvasRenderingContext2D, v: HTMLVideoElement, comp: Composition, abs: number,
                                clipStart: number, dur: number, W: number, H: number) {
  const vw = v.videoWidth, vh = v.videoHeight
  const bg = comp.background || { type: 'blur', color: '#000000' }
  ctx.save()
  if (bg.type === 'color') { ctx.fillStyle = bg.color || '#000'; ctx.fillRect(0, 0, W, H) }
  else {
    const k = Math.max(W / vw, H / vh)
    if (bg.type === 'blur') ctx.filter = 'blur(10px) brightness(0.93)'
    ctx.drawImage(v, (W - vw * k) / 2, (H - vh * k) / 2, vw * k, vh * k)
    ctx.filter = 'none'
  }
  const rel = abs - clipStart
  for (const l of comp.layers) {
    const fx = effectAt(l, rel, dur)
    if (!fx || fx.alpha <= 0) continue
    const [sx, sy, sw, sh] = takenPx(l, abs, vw, vh)
    let dw = l.dst.w * W, dh = l.dst.h * H
    let dx = l.dst.x * W, dy = l.dst.y * H
    if (fx.scale !== 1) { const cx = dx + dw / 2, cy = dy + dh / 2; dw *= fx.scale; dh *= fx.scale; dx = cx - dw / 2; dy = cy - dh / 2 }
    dy += fx.dy * H
    ctx.save()
    ctx.globalAlpha = fx.alpha
    shapePath(ctx, l.shape, dx, dy, dw, dh, l.path)
    ctx.clip()
    ctx.drawImage(v, sx, sy, sw, sh, dx, dy, dw, dh)
    ctx.restore()
    if (l.border) {
      ctx.save()
      ctx.globalAlpha = fx.alpha
      const bw = 6 * W / OUT_W
      ctx.lineWidth = bw; ctx.strokeStyle = l.border_color || '#fff'
      if (l.shape === 'free') shapePath(ctx, l.shape, dx, dy, dw, dh, l.path)
      else shapePath(ctx, l.shape, dx + bw / 2, dy + bw / 2, dw - bw, dh - bw)
      ctx.stroke()
      ctx.restore()
    }
  }
  ctx.restore()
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
export function newLayer(src: Box, ratio: number, n: number): Layer {
  const aspectPx = src.w * ratio / src.h               // largeur / hauteur en pixels de la zone prise
  let w = 0.6, h = w * OUT_W / aspectPx / OUT_H
  if (h > 0.6) { h = 0.6; w = h * OUT_H * aspectPx / OUT_W }
  return {
    id: `l${Date.now().toString(36)}`, name: `Calque ${n}`, src, dst: { x: r3((1 - w) / 2), y: r3((1 - h) / 2), w: r3(w), h: r3(h) },
    shape: 'round', border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut',
  }
}

/** Résultat d'un suivi appliqué à un calque : zone suivie, et si l'élément ne passe qu'un moment, calque montré
 *  seulement là (rebond à l'entrée, fondu à la sortie). Rend (modification, phrase pour l'utilisateur). */
export function trackPatch(l: Layer, r: { points: number[][]; window: [number, number] | null; quality?: number; method?: string },
                           at: number, box: Box, clip: { start: number; end: number }): [Partial<Layer>, string] {
  const dur = clip.end - clip.start
  const patch: Partial<Layer> = { track: { t: Math.round(at * 100) / 100, points: r.points, quality: r.quality, method: r.method }, src: box,
    follow_size: l.follow_size ?? (r.points[0]?.length >= 5) }
  const q = r.quality != null ? ` (fiabilité ${Math.round(r.quality * 100)} %)` : ''
  if (r.window && l.start == null && l.end == null && r.window[1] - r.window[0] < dur - 0.5) {
    Object.assign(patch, { start: Math.round((r.window[0] - clip.start) * 100) / 100, end: Math.round((r.window[1] - clip.start) * 100) / 100,
      enter: l.enter === 'cut' ? 'pop' : l.enter, exit: l.exit === 'cut' ? 'fade' : l.exit })
    return [patch, `Élément suivi${q}, visible de ${fmtTime(r.window[0] - clip.start, true)} à ${fmtTime(r.window[1] - clip.start, true)} : le calque n’apparaît que là.`]
  }
  return [patch, `Élément suivi sur tout le moment${q}.`]
}

/** Calque tracé à main levée : zone prise = rectangle englobant, contour gardé (en parts de la place). */
export function lassoLayer(pts: [number, number][], ratio: number, n: number): Layer | null {
  if (pts.length < 6) return null
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1])
  const x0 = Math.min(...xs), y0 = Math.min(...ys), x1 = Math.max(...xs), y1 = Math.max(...ys)
  if (x1 - x0 < 0.03 || y1 - y0 < 0.03) return null
  const src = { x: r3(x0), y: r3(y0), w: r3(x1 - x0), h: r3(y1 - y0) }
  // Contour simplifié (un point tous les ~1 % du périmètre) : 200 points au plus.
  const step = Math.max(1, Math.ceil(pts.length / 120))
  const path = pts.filter((_, i) => i % step === 0).map(([x, y]) => [r3((x - x0) / (x1 - x0)), r3((y - y0) / (y1 - y0))] as [number, number])
  return { ...newLayer(src, ratio, n), name: `Détourage ${n}`, shape: 'free', path, border: false }
}

/** Zones déplaçables et redimensionnables dans un cadre (coordonnées en parts 0-1). Dessiner : glisser sur le vide. */
export function BoxEditor({ boxes, selected, onSelect, onChange, onDraw, onLasso, tone, extra }: {
  /** aspect : largeur / hauteur (en parts) gardée quand on agrandit par le coin. */
  boxes: { id: string; box: Box; label: string; shape?: Shape; aspect?: number }[]; selected: string | null
  onSelect: (id: string) => void; onChange: (id: string, b: Box) => void; onDraw?: (b: Box) => void; tone: 'src' | 'dst'
  /** Tracé à main levée (au lieu d'un rectangle) : contour en parts du cadre. */
  onLasso?: (pts: [number, number][]) => void
  extra?: ReactNode
}) {
  const [lasso, setLasso] = useState<[number, number][] | null>(null)
  const root = useRef<HTMLDivElement>(null)
  const drag = useRef<{ id: string | null; kind: 'move' | 'size' | 'draw'; x0: number; y0: number; b0: Box; aspect?: number } | null>(null)
  const [draft, setDraft] = useState<Box | null>(null)
  const pt = (e: RPointerEvent) => {
    const r = root.current!.getBoundingClientRect()
    return { x: clamp((e.clientX - r.left) / r.width, 0, 1), y: clamp((e.clientY - r.top) / r.height, 0, 1) }
  }
  const start = (e: RPointerEvent, id: string | null, kind: 'move' | 'size' | 'draw', b0: Box, aspect?: number) => {
    e.stopPropagation(); e.preventDefault()
    // Une autre zone : un premier appui la choisit seulement (elle passe devant), sans rien déplacer.
    if (id && id !== selected) { onSelect(id); return }
    root.current?.setPointerCapture(e.pointerId)
    const p = pt(e)
    drag.current = { id, kind, x0: p.x, y0: p.y, b0, aspect }
  }
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d) return
    const p = pt(e), dx = p.x - d.x0, dy = p.y - d.y0
    if (d.kind === 'draw' && onLasso) {
      setLasso(l => [...(l || [[d.x0, d.y0]]), [p.x, p.y]])
    } else if (d.kind === 'draw') {
      setDraft({ x: Math.min(d.x0, p.x), y: Math.min(d.y0, p.y), w: Math.abs(dx), h: Math.abs(dy) })
    } else if (d.kind === 'move' && d.id) {
      onChange(d.id, { ...d.b0, x: r3(clamp(d.b0.x + dx, 0, 1 - d.b0.w)), y: r3(clamp(d.b0.y + dy, 0, 1 - d.b0.h)) })
    } else if (d.id && d.aspect) {
      // Proportions gardées : la zone prise a toujours la forme de sa place (ce qu'on voit = ce qui sort).
      let w = Math.max(d.b0.w + dx, (d.b0.h + dy) * d.aspect, 0.04)
      w = Math.min(w, 1 - d.b0.x, (1 - d.b0.y) * d.aspect)
      onChange(d.id, { ...d.b0, w: r3(w), h: r3(w / d.aspect) })
    } else if (d.id) {
      onChange(d.id, { ...d.b0, w: r3(clamp(d.b0.w + dx, 0.04, 1 - d.b0.x)), h: r3(clamp(d.b0.h + dy, 0.04, 1 - d.b0.y)) })
    }
  }
  const up = () => {
    const d = drag.current
    drag.current = null
    if (d?.kind === 'draw' && onLasso && lasso) onLasso(lasso)
    setLasso(null)
    if (d?.kind === 'draw' && draft && draft.w > 0.03 && draft.h > 0.03 && onDraw) onDraw({ x: r3(draft.x), y: r3(draft.y), w: r3(draft.w), h: r3(draft.h) })
    setDraft(null)
  }
  const pct = (b: Box) => ({ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` })
  return (
    <div ref={root} className={`pc-boxes pc-boxes-${tone}${onDraw || onLasso ? ' draw' : ''}`} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
         onPointerDown={e => (onDraw || onLasso) && start(e, null, 'draw', { x: 0, y: 0, w: 0, h: 0 })}>
      {extra}
      {[...boxes].sort((a, b) => Number(a.id === selected) - Number(b.id === selected)).map(({ id, box, label, shape, aspect }) => (
        <span key={id} className={`pc-box${id === selected ? ' on' : ''}${shape === 'circle' ? ' circle' : ''}`} style={pct(box)}
              onPointerDown={e => start(e, id, 'move', box)}>
          <b className="pc-box-label">{label}</b>
          {id === selected && <i className="pc-box-size" onPointerDown={e => start(e, id, 'size', box, aspect)} aria-label="Agrandir" />}
        </span>
      ))}
      {draft && <span className="pc-box draft" style={pct(draft)} />}
      {lasso && (
        <svg className="pc-lasso" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
          <polyline points={lasso.map(p => p.join(',')).join(' ')} vectorEffect="non-scaling-stroke" />
        </svg>
      )}
    </div>
  )
}

/** Panneau des calques du moment. `flush` enregistre le brouillon avant un appel au serveur (modèle, IA). */
export type Drawing = false | 'rect' | 'lasso'

export function ComposePanel({ jobId, clip, ratio, t, templates, layerSel, onLayerSel, onChange, flush, drawing, onDrawing, onAi, readOnly,
                               candidates, onCandidates, onPick }: {
  jobId: string; clip: Clip; ratio: number; t: number; templates: { id: string; label: string }[]
  layerSel: string | null; onLayerSel: (id: string | null) => void; onChange: (c: Composition) => void
  flush: () => Promise<void>; drawing: Drawing; onDrawing: (v: Drawing) => void; onAi: () => void; readOnly?: boolean
  candidates: api.Candidate[] | null; onCandidates: (c: api.Candidate[] | null) => void; onPick: (c: api.Candidate) => void
}) {
  const run = useAdmin()
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [note, setNote] = useState('')
  const comp = clip.composition
  const dur = clip.end - clip.start
  const layers = comp?.layers || []
  const layer = layers.find(l => l.id === layerSel) || null
  const set = (patch: Partial<Composition>) => comp && onChange({ ...comp, ...patch })
  const setLayer = (id: string, patch: Partial<Layer>) => comp && onChange({ ...comp, layers: comp.layers.map(l => l.id === id ? { ...l, ...patch } : l) })

  const call = async (what: string, fn: () => Promise<void>) => {
    setBusy(what); setErr(''); setNote('')
    try { await flush(); await fn() } catch (e) { setErr(errorText(e)) } finally { setBusy(null) }
  }
  const useTemplate = (name: string) => call(name, async () => {
    const r = await run(() => api.clipTemplate(jobId, clip.id, name))
    onChange(r.composition); onLayerSel(r.composition.layers[r.composition.layers.length - 1]?.id || null)
  })
  const track = (l: Layer) => call('track', async () => {
    const at = clamp(t, clip.start, clip.end)
    const r = await run(() => api.trackZone(jobId, { t: at, box: srcAt(l, at), start: clip.start, end: clip.end }))
    if (!r.points.length) { setErr('Élément introuvable sur ce moment : choisissez une zone plus nette.'); return }
    const [patch, msg] = trackPatch(l, r, at, srcAt(l, at), clip)
    setNote(msg)
    setLayer(l.id, patch)
  })
  const scan = () => call('scan', async () => {
    const r = await run(() => api.detect(jobId, { t: t >= clip.start && t <= clip.end ? t : null, start: clip.start, end: clip.end }))
    onCandidates(r.items)
    if (!r.items.length) setNote('Rien de net ne bouge dans ce moment : tracez la zone vous-même.')
  })
  const moveZ = (id: string, d: -1 | 1) => {
    if (!comp) return
    const i = comp.layers.findIndex(l => l.id === id), j = i + d
    if (j < 0 || j >= comp.layers.length) return
    const ls = [...comp.layers];[ls[i], ls[j]] = [ls[j], ls[i]]
    set({ layers: ls })
  }
  const remove = (id: string) => { if (comp) { set({ layers: comp.layers.filter(l => l.id !== id) }); onLayerSel(null) } }
  const rel = (v: number) => Math.round(clamp(v, 0, dur) * 10) / 10

  return (
    <div className="col" style={{ gap: 10 }}>
      {err && <Msg kind="err">{err}</Msg>}
      {note && <Msg kind="ok">{note}</Msg>}
      <div className="pc-ai-card">
        <span className="pc-ai-ico" aria-hidden="true"><Icon name="star" size={16} /></span>
        <span className="col" style={{ gap: 2, minWidth: 0, flex: 1 }}>
          <b className="small">{comp?.by === 'claude' ? 'Montage proposé par l’IA' : 'Montage par l’IA'}</b>
          <span className="tiny muted pc-clamp2">{comp?.by === 'claude' && comp.reason ? comp.reason : 'Claude regarde le moment et place les calques (tête, jeu, élément suivi). Une consigne est possible.'}</span>
        </span>
        <button type="button" className="btn btn-sm" disabled={readOnly} onClick={onAi}>{comp?.by === 'claude' ? 'Refaire' : 'Monter'}</button>
      </div>
      <span className="pc-label">Modèles</span>
      <div className="pc-tpls" role="group" aria-label="Modèles">
        {templates.map(tp => (
          <button key={tp.id} type="button" className="pc-tpl" aria-pressed={comp?.template === tp.id} disabled={!!busy || readOnly} onClick={() => useTemplate(tp.id)}>
            <TemplateIcon id={tp.id} />
            <span>{busy === tp.id ? '…' : tp.label}</span>
          </button>
        ))}
      </div>
      {comp && <>
        <div className="field">Fond
          <Seg label="Fond" value={comp.background.type} options={BGS} onChange={type => set({ background: { ...comp.background, type } })} />
          {comp.background.type === 'color' && (
            <input type="color" className="pc-color" value={comp.background.color || '#000000'} aria-label="Couleur du fond"
                   onChange={e => set({ background: { ...comp.background, color: e.target.value } })} />
          )}
        </div>
        <div className="pc-detect">
          <button type="button" className="btn btn-sm" disabled={!!busy || readOnly || layers.length >= 6} onClick={scan}>
            <Icon name="eye" size={15} />{busy === 'scan' ? 'Analyse du mouvement…' : 'Repérer ce qui bouge'}
          </button>
          {candidates && candidates.length > 0 && (
            <div className="pc-cands" role="list" aria-label="Éléments repérés">
              {candidates.map((c, i) => (
                <button key={i} type="button" role="listitem" className={`pc-cand pc-cand-${c.kind}`} onClick={() => onPick(c)}>
                  <b className="small">{c.label}</b><span className="tiny muted">{fmtTime(c.t - clip.start, true)} · {Math.round(c.score * 100)} %</span>
                </button>
              ))}
              <button type="button" className="linkbtn tiny" onClick={() => onCandidates(null)}>Masquer</button>
            </div>
          )}
          {candidates && candidates.length > 0 && <span className="tiny muted">Touchez un élément (ici ou sur l’image) : il devient un calque suivi, montré seulement quand il est là.</span>}
        </div>
        <div className="col pc-layers" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span className="small"><b>Calques</b> <span className="muted">(le dernier passe devant ; sous-titres toujours au-dessus)</span></span>
            <span className="row-nw" style={{ gap: 6 }}>
              <button type="button" className={`btn btn-sm${drawing === 'rect' ? ' btn-primary' : ''}`} disabled={layers.length >= 6 || readOnly} onClick={() => onDrawing(drawing === 'rect' ? false : 'rect')}>
                <Icon name="plus" size={15} />{drawing === 'rect' ? 'Tracez…' : 'Rectangle'}
              </button>
              <button type="button" className={`btn btn-sm${drawing === 'lasso' ? ' btn-primary' : ''}`} disabled={layers.length >= 6 || readOnly} onClick={() => onDrawing(drawing === 'lasso' ? false : 'lasso')}>
                <Icon name="edit" size={15} />{drawing === 'lasso' ? 'Détourez…' : 'Main levée'}
              </button>
            </span>
          </div>
          {[...layers].reverse().map(l => (
            <div key={l.id} className={`pc-layer${l.id === layerSel ? ' on' : ''}`} onClick={() => onLayerSel(l.id)}>
              <span className="pc-layer-name">{l.name}{l.track ? ' · suivi' : ''}{l.start != null || l.end != null ? ` · ${fmtTime(windowOf(l, dur)[0], true)}–${fmtTime(windowOf(l, dur)[1], true)}` : ''}</span>
              <button type="button" className="btn btn-sm btn-ghost" aria-label="Monter" onClick={e => { e.stopPropagation(); moveZ(l.id, 1) }}>↑</button>
              <button type="button" className="btn btn-sm btn-ghost" aria-label="Descendre" onClick={e => { e.stopPropagation(); moveZ(l.id, -1) }}>↓</button>
              <button type="button" className="btn btn-sm btn-ghost btn-danger" aria-label="Supprimer" onClick={e => { e.stopPropagation(); remove(l.id) }}><Icon name="trash" size={14} /></button>
            </div>
          ))}
          {!layers.length && <span className="tiny muted">Aucun calque : choisissez un modèle ou ajoutez une zone.</span>}
        </div>
        {layer && <LayerProps layer={layer} dur={dur} relNow={rel(t - clip.start)} busy={busy === 'track'}
                              onPatch={p => setLayer(layer.id, p)} onTrack={() => track(layer)} />}
      </>}
      {!comp && <span className="tiny muted">Choisissez un modèle (ou demandez à l’IA) pour composer l’image en calques : zones de la vidéo posées où vous voulez sur l’image verticale.</span>}
      <span className="tiny muted">Ratio de la source : {ratio.toFixed(2)} · zone prise : sur l’image de gauche ; place : sur l’aperçu.</span>
    </div>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="field">{label}{children}</div>
}

function LayerProps({ layer, dur, relNow, busy, onPatch, onTrack }: {
  layer: Layer; dur: number; relNow: number; busy: boolean; onPatch: (p: Partial<Layer>) => void; onTrack: () => void
}) {
  const [a, b] = windowOf(layer, dur)
  const whole = layer.start == null && layer.end == null
  return (
    <div className="card col pc-layer-props" style={{ gap: 10 }}>
      <label className="field">Nom
        <input className="input" maxLength={40} value={layer.name} onChange={e => onPatch({ name: e.target.value })} />
      </label>
      <Row label="Forme"><Seg label="Forme" value={layer.shape} options={layer.path?.length ? [...SHAPES, ['free', 'Détouré'] as [Shape, string]] : SHAPES} onChange={shape => onPatch({ shape })} /></Row>
      <label className="field">Zoom <span className="field-hint">{(layer.zoom || 1).toFixed(2).replace('.', ',')}× {(layer.zoom || 1) > 1 ? '(resserré sur l’élément)' : (layer.zoom || 1) < 1 ? '(plus large)' : ''}</span>
        <input type="range" min={0.5} max={4} step={0.05} value={layer.zoom || 1} onChange={e => onPatch({ zoom: Number(e.target.value) })} />
      </label>
      <label className="row-nw" style={{ gap: 10 }}>
        <input type="checkbox" role="switch" className="nt-switch" checked={layer.border} onChange={e => onPatch({ border: e.target.checked })} />
        <span className="small">Bordure</span>
        {layer.border && <input type="color" className="pc-color" value={layer.border_color} aria-label="Couleur de la bordure" onChange={e => onPatch({ border_color: e.target.value })} />}
      </label>
      <div className="field">Suivi
        <div className="row" style={{ gap: 6 }}>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={onTrack}>
            <Icon name="eye" size={15} />{busy ? 'Suivi en cours…' : layer.track ? 'Refaire le suivi ici' : 'Suivre cet élément'}
          </button>
          {layer.track && <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPatch({ track: null, follow_size: false })}>Zone fixe</button>}
        </div>
        {layer.track && (layer.track.points[0]?.length ?? 0) >= 5 && (
          <label className="row-nw" style={{ gap: 10 }}>
            <input type="checkbox" role="switch" className="nt-switch" checked={!!layer.follow_size} onChange={e => onPatch({ follow_size: e.target.checked })} />
            <span className="small">Suivre sa taille <span className="muted">(l’élément garde la même taille à l’écran quand il s’approche ou s’éloigne)</span></span>
          </label>
        )}
        <span className="field-hint">{layer.track ? `${layer.track.points.length} positions${layer.track.quality != null ? `, fiabilité ${Math.round(layer.track.quality * 100)} %` : ''} : la zone prise suit l’élément (moto, ballon, personne…).`
          : 'Placez la zone sur l’élément à l’image en cours, puis « Suivre » : elle le suit sur tout le moment.'}</span>
      </div>
      <div className="field">Affichage
        <label className="row-nw" style={{ gap: 10 }}>
          <input type="checkbox" role="switch" className="nt-switch" checked={whole}
                 onChange={e => onPatch(e.target.checked ? { start: null, end: null } : { start: 0, end: Math.round(dur * 10) / 10 })} />
          <span className="small">Pendant tout le moment</span>
        </label>
        {!whole && (
          <div className="row" style={{ gap: 6 }}>
            <span className="tiny muted">De</span>
            <input className="input pc-num" type="number" step={0.1} min={0} max={dur} value={a} onChange={e => onPatch({ start: Number(e.target.value) })} />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPatch({ start: relNow })}>ici</button>
            <span className="tiny muted">à</span>
            <input className="input pc-num" type="number" step={0.1} min={0} max={dur} value={b} onChange={e => onPatch({ end: Number(e.target.value) })} />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPatch({ end: relNow })}>ici</button>
            <span className="tiny muted">s</span>
          </div>
        )}
      </div>
      <Row label="Entrée"><Seg label="Effet d’entrée" value={layer.enter} options={EFFECTS} onChange={enter => onPatch({ enter })} /></Row>
      <Row label="Sortie"><Seg label="Effet de sortie" value={layer.exit} options={EFFECTS} onChange={exit => onPatch({ exit })} /></Row>
    </div>
  )
}

/** Pictogramme 9:16 d'un modèle (où vont la tête et le jeu). */
function TemplateIcon({ id }: { id: string }) {
  const r = (x: number, y: number, w: number, h: number, k = '') => <rect key={`${x}${y}${k}`} x={x} y={y} width={w} height={h} rx={1.5} className={k} />
  const parts: Record<string, ReactNode[]> = {
    plein: [r(1, 1, 16, 30, 'g')],
    facecam_haut: [r(1, 1, 16, 12, 'f'), r(1, 13, 16, 18, 'g')],
    facecam_bas: [r(1, 1, 16, 18, 'g'), r(1, 19, 16, 12, 'f')],
    incrustation: [r(1, 1, 16, 30, 'g'), <circle key="c" cx={6} cy={6} r={4} className="f" />],
    duo: [r(1, 1, 16, 15, 'f'), r(1, 16, 16, 15, 'f2')],
    flou_centre: [r(1, 1, 16, 30, 'b'), r(1, 11, 16, 10, 'g')],
  }
  return <svg className="pc-tpl-ico" viewBox="0 0 18 32" aria-hidden="true">{parts[id] || parts.plein}</svg>
}
