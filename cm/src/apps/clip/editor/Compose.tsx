// Proto Cut : mise en page par calques d'un moment (cadrage « compose », rendu par api/src/cm/apps/clip/compose.py).
// - drawFrame : dessine sur l'aperçu 9:16 le plan d'image de core/apps/clip/editor/clip-compose.ts (même image que le rendu ffmpeg).
// - BoxEditor : zones déplaçables (milieu) et redimensionnables (coin), sur la source (zone prise) ou sur l'aperçu (place).
// - ComposePanel : modèles, montage proposé par l'IA, liste des calques (ordre = empilement), forme, bord, suivi,
//   fenêtre d'affichage et effets.
import { useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react'
import { Icon, Msg, Seg } from '../../../ui/ui'
import { errorText, useAdmin } from '../../espace/settings'
import * as api from '../api'
import type { Box, Clip, Composition, Layer, Shape, Template } from '../api'
import { fmtTime } from '../../../core/apps/clip/jobs/clip.ts'
import {
  BGS, EFFECTS, SHAPES, borderShape, boxDrawn, clamp, drawBox, moveBox, resizeBox, srcAt, trackPatch, windowOf,
  type Frame, type Rect,
} from '../../../core/apps/clip/editor/clip-compose.ts'

function shapePath(ctx: CanvasRenderingContext2D, shape: Shape, [x, y, w, h]: Rect, radius: number, path: [number, number][] | null) {
  ctx.beginPath()
  if (shape === 'free' && path) {
    path.forEach(([px, py], i) => i ? ctx.lineTo(x + px * w, y + py * h) : ctx.moveTo(x + px * w, y + py * h))
    ctx.closePath()
  } else if (shape === 'circle' || shape === 'free') ctx.ellipse(x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2)
  else if (shape === 'round') ctx.roundRect(x, y, w, h, radius)
  else ctx.rect(x, y, w, h)
}

/** Dessine un plan d'image sur le canvas : fond, vidéo principale, puis calques. */
export function drawFrame(ctx: CanvasRenderingContext2D, v: HTMLVideoElement, f: Frame) {
  ctx.save()
  const bg = f.background
  if (bg?.kind === 'color') { ctx.fillStyle = bg.color; ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height) }
  else if (bg) {
    if (bg.blur || bg.brightness !== 1) ctx.filter = `blur(${bg.blur}px) brightness(${bg.brightness})`
    ctx.drawImage(v, ...bg.src, ...bg.dst)
    ctx.filter = 'none'
  }
  if (f.video) ctx.drawImage(v, ...f.video.src, ...f.video.dst)
  for (const l of f.layers) {
    ctx.save()
    ctx.globalAlpha = l.alpha
    shapePath(ctx, l.shape, l.dst, l.radius, l.path)
    ctx.clip()
    ctx.drawImage(v, ...l.src, ...l.dst)
    ctx.restore()
    if (l.border) {
      ctx.save()
      ctx.globalAlpha = l.alpha
      ctx.lineWidth = l.borderWidth; ctx.strokeStyle = l.border
      const b = borderShape(l)
      shapePath(ctx, l.shape, b.rect, b.radius, l.path)
      ctx.stroke()
      ctx.restore()
    }
  }
  ctx.restore()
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
    const el = root.current
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { x: clamp((e.clientX - r.left) / r.width, 0, 1), y: clamp((e.clientY - r.top) / r.height, 0, 1) }
  }
  const start = (e: RPointerEvent, id: string | null, kind: 'move' | 'size' | 'draw', b0: Box, aspect?: number) => {
    e.stopPropagation(); e.preventDefault()
    // Une autre zone : un premier appui la choisit seulement (elle passe devant), sans rien déplacer.
    if (id && id !== selected) { onSelect(id); return }
    root.current?.setPointerCapture(e.pointerId)
    const p = pt(e)
    if (!p) return
    drag.current = { id, kind, x0: p.x, y0: p.y, b0, aspect }
  }
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d) return
    const p = pt(e)
    if (!p) return
    const dx = p.x - d.x0, dy = p.y - d.y0
    if (d.kind === 'draw' && onLasso) {
      setLasso(l => [...(l || [[d.x0, d.y0]]), [p.x, p.y]])
    } else if (d.kind === 'draw') {
      setDraft(drawBox(d.x0, d.y0, p.x, p.y))
    } else if (d.kind === 'move' && d.id) {
      onChange(d.id, moveBox(d.b0, dx, dy))
    } else if (d.id) {
      onChange(d.id, resizeBox(d.b0, dx, dy, d.aspect))
    }
  }
  const up = () => {
    const d = drag.current
    drag.current = null
    if (d?.kind === 'draw' && onLasso && lasso) onLasso(lasso)
    setLasso(null)
    if (d?.kind === 'draw' && draft && boxDrawn(draft) && onDraw) onDraw(draft)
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
  jobId: string; clip: Clip; ratio: number; t: number; templates: Template[]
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
  const applyTemplate = (name: string) => call(name, async () => {
    const r = await run(() => api.clipTemplate(jobId, clip.id, name))
    onChange(r.composition); onLayerSel(r.composition.layers.at(-1)?.id || null)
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
          <button key={tp.id} type="button" className="pc-tpl" aria-pressed={comp?.template === tp.id} disabled={!!busy || readOnly} onClick={() => applyTemplate(tp.id)}>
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
            <input className="input pc-num" type="number" step={0.1} min={0} max={dur} aria-invalid={false} value={a} onChange={e => onPatch({ start: Number(e.target.value) })} />
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => onPatch({ start: relNow })}>ici</button>
            <span className="tiny muted">à</span>
            <input className="input pc-num" type="number" step={0.1} min={0} max={dur} aria-invalid={false} value={b} onChange={e => onPatch({ end: Number(e.target.value) })} />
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
