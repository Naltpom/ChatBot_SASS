// Proto Cut : la vidéo d'origine sous l'aperçu, avec ce que le clip en garde. Cadre 9:16 (plein s'il est celui du rendu,
// en pointillés s'il n'est qu'indicatif), cible suivie, zones prises par les calques et texte du panneau. Gestes : glisser
// le cadre (Fixe), toucher la cible (Cible), régler les zones des calques. En lecture seule, chaque calque montre la zone
// qu'il prend vraiment à l'instant (zoom et taille suivie compris).
import { useRef, type PointerEvent as RPointerEvent, type RefObject } from 'react'
import type { Box, Candidate, Clip, Composition, Layer } from '../api'
import { BoxEditor, type Drawing } from './Compose'
import { useSourceFollow } from './useSourceFollow'
import { fmtTime } from '../../../core/apps/clip/jobs/clip.ts'
import { lassoLayer, newLayer, srcAspect, srcAt } from '../../../core/apps/clip/editor/clip-compose.ts'
import { framePanel, sourceCropBox, takenZones } from '../../../core/apps/clip/editor/clip-frame-plan.ts'

const COMPOSE_TEXT = 'Vidéo d’origine : réglez ici la zone prise par chaque calque, et sa place sur l’aperçu.'
const COMPOSE_READ_TEXT = 'Vidéo d’origine : zone prise par chaque calque.'
const pct = (v: number) => `${v * 100}%`

export interface SourceFrameProps {
  /** Vidéo d'origine, lue aussi par l'aperçu 9:16 qui la dessine. */
  video: RefObject<HTMLVideoElement>
  src: string
  clip: Clip
  /** Largeur / hauteur de la source. */
  ratio: number
  /** Lecteur du clip.mp4 en « Clip créé » quand la vidéo d'origine est visible : elle le suit alors, muette, et son
   *  instant s'affiche dessous ; null sinon. */
  mp4: HTMLVideoElement | null
  /** Instant de la source (s) où montrer le cadre, la cible et les zones, hors suivi du clip.mp4. */
  t: number
  /** Faux : rien ne se déplace ni ne se trace. */
  editable: boolean
  hidden: boolean
  onPatch: (patch: Partial<Clip>) => void
  layerSel: string | null
  onLayerSel: (id: string) => void
  drawing: Drawing
  onDrawing: (d: Drawing) => void
  candidates: Candidate[] | null
  onPick: (c: Candidate) => void
  onError: (message: string) => void
}

export default function SourceFrame(p: SourceFrameProps) {
  const { video, src, clip, ratio, editable, hidden, onPatch } = p
  const followed = useSourceFollow(p.mp4, video, clip)
  const following = followed != null
  const t = followed ?? p.t
  const frame = useRef<HTMLDivElement>(null)
  const composing = clip.layout === 'compose'
  const crop = composing ? null : sourceCropBox(clip, t, ratio)
  const onPointer = (e: RPointerEvent, kind: 'down' | 'move') => {
    if (!editable || composing || (kind === 'move' && e.buttons === 0)) return
    const el = frame.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const x = Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y = Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1)
    if (clip.layout === 'fixed') { if (kind === 'down') (e.target as HTMLElement).setPointerCapture?.(e.pointerId); onPatch({ crop_x: Math.round(x * 1000) / 1000 }) }
    else if (clip.layout === 'track' && kind === 'down') onPatch({ target: { t: Math.round(t * 100) / 100, x, y, w: 0.18, h: 0.3 } })
  }
  return (
    <div className={`pc-st-src${hidden ? ' pc-hidden' : ''}`}>
      <div className="pc-ed-frame" ref={frame} onPointerDown={e => onPointer(e, 'down')} onPointerMove={e => onPointer(e, 'move')}>
        <video ref={video} src={src} playsInline preload="auto" muted={following} />
        {crop && (
          <span className={`pc-ed-crop${editable && clip.layout === 'fixed' ? ' drag' : ''}${crop.real ? '' : ' indicative'}`}
                style={{ left: pct(crop.box.x), top: pct(crop.box.y), width: pct(crop.box.w), height: pct(crop.box.h) }} />
        )}
        {clip.layout === 'track' && clip.target && (
          <span className="pc-ed-target" style={{ left: pct(clip.target.x), top: pct(clip.target.y) }} title={`Cible à ${fmtTime(clip.target.t)}`} />
        )}
        {editable && clip.layout === 'track' && !clip.target && <span className="pc-ed-hint">Touchez la personne ou l’objet à suivre</span>}
        {editable && clip.layout === 'fixed' && <span className="pc-ed-hint">Faites glisser le cadre</span>}
        {composing && clip.composition && (editable ? <LayerZones {...p} composition={clip.composition} /> : takenZones(clip, t, ratio).map(z => (
          <span key={z.id} className={`pc-ed-zone${z.shape === 'circle' ? ' circle' : ''}`} style={{ left: pct(z.box.x), top: pct(z.box.y), width: pct(z.box.w), height: pct(z.box.h) }}>
            <b>{z.name}</b>
          </span>
        )))}
        {composing && editable && p.drawing && <span className="pc-ed-hint">{p.drawing === 'lasso' ? 'Entourez l’élément d’un trait continu' : 'Tracez la zone à prendre'}</span>}
      </div>
      {following && <span className="tiny pc-ed-time">Vidéo d’origine à {fmtTime(t, true)}</span>}
      <span className="tiny muted">{composing ? editable ? COMPOSE_TEXT : COMPOSE_READ_TEXT : framePanel(clip, ratio).text}</span>
    </div>
  )
}

/** Zone prise déplacée : un calque suivi garde sa trajectoire, décalée d'autant. */
function movedSrc(l: Layer, box: Box, t: number): Layer {
  if (!l.track) return { ...l, src: box }
  const cur = srcAt(l, t)
  const dx = box.x + box.w / 2 - (cur.x + cur.w / 2), dy = box.y + box.h / 2 - (cur.y + cur.h / 2)
  return { ...l, src: { ...box }, track: { ...l.track, points: l.track.points.map(q => [q[0], q[1] + dx, q[2] + dy, ...q.slice(3)] as typeof q) } }
}

function LayerZones({ composition: comp, ratio, t, onPatch, layerSel, onLayerSel, drawing, onDrawing, candidates, onPick, onError }: SourceFrameProps & { composition: Composition }) {
  const set = (c: Composition) => onPatch({ composition: c, layout: 'compose' })
  return (
    <BoxEditor tone="src" selected={layerSel} onSelect={onLayerSel}
               boxes={comp.layers.map(l => ({ id: l.id, box: srcAt(l, t), label: l.name, shape: l.shape, aspect: srcAspect(l.dst, ratio) }))}
               onChange={(id, box) => set({ ...comp, layers: comp.layers.map(l => l.id === id ? movedSrc(l, box, t) : l) })}
               onLasso={drawing === 'lasso' ? pts => {
                 const l = lassoLayer(pts, ratio, comp.layers.length + 1)
                 onDrawing(false)
                 if (!l) { onError('Détourage trop petit : entourez l’élément d’un trait continu.'); return }
                 set({ ...comp, layers: [...comp.layers, l] }); onLayerSel(l.id)
               } : undefined}
               extra={candidates?.map((c, i) => (
                 <button key={`cand${i}`} type="button" className={`pc-cand-box pc-cand-${c.kind}`} title={c.label}
                         style={{ left: pct(c.box.x), top: pct(c.box.y), width: pct(c.box.w), height: pct(c.box.h) }}
                         onPointerDown={e => e.stopPropagation()} onClick={() => onPick(c)}>
                   <b>{c.label}</b>
                 </button>
               ))}
               onDraw={drawing === 'rect' ? box => {
                 const l = newLayer(box, ratio, comp.layers.length + 1)
                 set({ ...comp, layers: [...comp.layers, l] }); onLayerSel(l.id); onDrawing(false)
               } : undefined} />
  )
}
