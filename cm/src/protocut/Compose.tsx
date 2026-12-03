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
export function trackCenter(points: [number, number, number][], t: number): [number, number] | null {
  if (!points.length) return null
  if (t <= points[0][0]) return [points[0][1], points[0][2]]
  for (let i = 1; i < points.length; i++) {
    const [t1, x1, y1] = points[i]
    if (t < t1) {
      const [t0, x0, y0] = points[i - 1]
      const k = t1 > t0 ? (t - t0) / (t1 - t0) : 0
      return [x0 + (x1 - x0) * k, y0 + (y1 - y0) * k]
    }
  }
  const last = points[points.length - 1]
  return [last[1], last[2]]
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

function shapePath(ctx: CanvasRenderingContext2D, shape: Shape, x: number, y: number, w: number, h: number) {
  ctx.beginPath()
  if (shape === 'circle') ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2)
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
    const s = srcAt(l, abs)
    let dw = l.dst.w * W, dh = l.dst.h * H
    let dx = l.dst.x * W, dy = l.dst.y * H
    if (fx.scale !== 1) { const cx = dx + dw / 2, cy = dy + dh / 2; dw *= fx.scale; dh *= fx.scale; dx = cx - dw / 2; dy = cy - dh / 2 }
    dy += fx.dy * H
    // Zone prise à la forme de la place (« increase » + recadrage au centre, comme ffmpeg).
    let sw = s.w * vw, sh = s.h * vh
    const sx0 = s.x * vw, sy0 = s.y * vh
    const target = dw / dh
    let sx = sx0, sy = sy0
    if (sw / sh > target) { const nw = sh * target; sx += (sw - nw) / 2; sw = nw } else { const nh = sw / target; sy += (sh - nh) / 2; sh = nh }
    ctx.save()
    ctx.globalAlpha = fx.alpha
    shapePath(ctx, l.shape, dx, dy, dw, dh)
    ctx.clip()
    ctx.drawImage(v, sx, sy, sw, sh, dx, dy, dw, dh)
    ctx.restore()
    if (l.border) {
      ctx.save()
      ctx.globalAlpha = fx.alpha
      const bw = 6 * W / OUT_W
      ctx.lineWidth = bw; ctx.strokeStyle = l.border_color || '#fff'
      shapePath(ctx, l.shape, dx + bw / 2, dy + bw / 2, dw - bw, dh - bw)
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

/** Zones déplaçables et redimensionnables dans un cadre (coordonnées en parts 0-1). Dessiner : glisser sur le vide. */
export function BoxEditor({ boxes, selected, onSelect, onChange, onDraw, tone }: {
  /** aspect : largeur / hauteur (en parts) gardée quand on agrandit par le coin. */
  boxes: { id: string; box: Box; label: string; shape?: Shape; aspect?: number }[]; selected: string | null
  onSelect: (id: string) => void; onChange: (id: string, b: Box) => void; onDraw?: (b: Box) => void; tone: 'src' | 'dst'
}) {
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
    if (d.kind === 'draw') {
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
    if (d?.kind === 'draw' && draft && draft.w > 0.03 && draft.h > 0.03 && onDraw) onDraw({ x: r3(draft.x), y: r3(draft.y), w: r3(draft.w), h: r3(draft.h) })
    setDraft(null)
  }
  const pct = (b: Box) => ({ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` })
  return (
    <div ref={root} className={`pc-boxes pc-boxes-${tone}${onDraw ? ' draw' : ''}`} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
         onPointerDown={e => onDraw && start(e, null, 'draw', { x: 0, y: 0, w: 0, h: 0 })}>
      {[...boxes].sort((a, b) => Number(a.id === selected) - Number(b.id === selected)).map(({ id, box, label, shape, aspect }) => (
        <span key={id} className={`pc-box${id === selected ? ' on' : ''}${shape === 'circle' ? ' circle' : ''}`} style={pct(box)}
              onPointerDown={e => start(e, id, 'move', box)}>
          <b className="pc-box-label">{label}</b>
          {id === selected && <i className="pc-box-size" onPointerDown={e => start(e, id, 'size', box, aspect)} aria-label="Agrandir" />}
        </span>
      ))}
      {draft && <span className="pc-box draft" style={pct(draft)} />}
    </div>
  )
}

/** Panneau des calques du moment. `flush` enregistre le brouillon avant un appel au serveur (modèle, IA). */
export function ComposePanel({ jobId, clip, ratio, t, templates, layerSel, onLayerSel, onChange, flush, drawing, onDrawing, onAi, readOnly }: {
  jobId: string; clip: Clip; ratio: number; t: number; templates: { id: string; label: string }[]
  layerSel: string | null; onLayerSel: (id: string | null) => void; onChange: (c: Composition) => void
  flush: () => Promise<void>; drawing: boolean; onDrawing: (v: boolean) => void; onAi: () => void; readOnly?: boolean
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
    const patch: Partial<Layer> = { track: { t: Math.round(at * 100) / 100, points: r.points }, src: srcAt(l, at) }
    if (r.window && l.start == null && l.end == null && r.window[1] - r.window[0] < dur - 0.5) {
      Object.assign(patch, { start: Math.round((r.window[0] - clip.start) * 100) / 100, end: Math.round((r.window[1] - clip.start) * 100) / 100,
        enter: l.enter === 'cut' ? 'pop' : l.enter, exit: l.exit === 'cut' ? 'fade' : l.exit })
      setNote(`Élément suivi, visible de ${fmtTime(r.window[0] - clip.start, true)} à ${fmtTime(r.window[1] - clip.start, true)} : le calque n’apparaît que là.`)
    } else setNote('Élément suivi sur tout le moment.')
    setLayer(l.id, patch)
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
        <div className="col pc-layers" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <span className="small"><b>Calques</b> <span className="muted">(le dernier passe devant ; sous-titres toujours au-dessus)</span></span>
            <button type="button" className={`btn btn-sm${drawing ? ' btn-primary' : ''}`} disabled={layers.length >= 6} onClick={() => onDrawing(!drawing)}>
              <Icon name="plus" size={15} />{drawing ? 'Tracez la zone sur l’image…' : 'Ajouter une zone'}
            </button>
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
      <Row label="Forme"><Seg label="Forme" value={layer.shape} options={SHAPES} onChange={shape => onPatch({ shape })} /></Row>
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
          {layer.track && <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPatch({ track: null })}>Zone fixe</button>}
        </div>
        <span className="field-hint">{layer.track ? `${layer.track.points.length} positions : la zone prise suit l’élément (moto, ballon, personne…).`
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
