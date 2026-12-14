// Proto Cut : frises de l'éditeur. Timeline : toute la vidéo (courbe d'audience, moments en bandes : un clic choisit,
// glisser déplace ou étire le moment choisi). Detail : ±20 s autour du moment, mots visibles, coupes du dérush, bornes au
// dixième.
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import type { Clip } from '../api'
import { fmtTime, heatmapPath, snapTime, type Word } from '../../../core/apps/clip/jobs/clip.ts'
import { DETAIL_PAD, dragBounds, pxToTime, visibleWords } from '../../../core/apps/clip/editor/clip-editor.ts'
import { isDerushOn } from '../../../core/apps/clip/editor/clip-derush.ts'

type Draft = Clip

/** Frise de toute la vidéo : courbe d'audience, moments en bandes (étirer par les bords, déplacer par le milieu). */
export function Timeline({ duration, clips, sel, t, heatmap, words, onSelect, onSeek, onBounds }: {
  duration: number; clips: Draft[]; sel: string | null; t: number; heatmap: [number, number, number][]; words: Word[]
  onSelect: (id: string) => void; onSeek: (t: number) => void; onBounds: (id: string, s: number, e: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const drag = useRef<{ id: string; kind: 'start' | 'end' | 'move'; x0: number; s0: number; e0: number; moved: boolean } | null>(null)
  const toT = useCallback((dx: number) => pxToTime(dx, box.current?.getBoundingClientRect().width ?? 0, duration), [duration])
  // Un moment non sélectionné : un clic le sélectionne seulement. Déplacer et étirer : sur le moment sélectionné, et après
  // un vrai glissé (6 px), pour qu'un simple clic ne décale rien.
  const down = (e: RPointerEvent, c: Draft, kind: 'start' | 'end' | 'move') => {
    e.stopPropagation()
    if (c.id !== sel) { onSelect(c.id); return }
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    drag.current = { id: c.id, kind, x0: e.clientX, s0: c.start, e0: c.end, moved: false }
  }
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d) return
    if (!d.moved && Math.abs(e.clientX - d.x0) < 6) return
    d.moved = true
    onBounds(d.id, ...dragBounds(d.kind, d.s0, d.e0, toT(e.clientX - d.x0), duration))
  }
  const up = () => {
    const d = drag.current
    drag.current = null
    const c = d && d.moved && clips.find(x => x.id === d.id)
    if (c) onBounds(c.id, snapTime(c.start, words, 'start', 0.6), snapTime(c.end, words, 'end', 0.6))
  }
  const pct = (v: number) => `${(v / (duration || 1)) * 100}%`
  return (
    <div className="pc-tl" ref={box} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
         onPointerDown={e => { const el = box.current; if (!el) return; const r = el.getBoundingClientRect(); onSeek((e.clientX - r.left) / r.width * duration) }}>
      {heatmap.length > 0 && (
        <svg viewBox="0 0 600 40" preserveAspectRatio="none" aria-hidden="true"><path d={heatmapPath(heatmap, duration, 600, 40)} className="pc-heat-area" /></svg>
      )}
      {clips.map(c => (
        <span key={c.id} className={`pc-tl-band${c.id === sel ? ' on' : ''}`} style={{ left: pct(c.start), width: pct(c.end - c.start) }}
              onPointerDown={e => down(e, c, 'move')}>
          {c.id === sel && <>
            <i className="pc-tl-h l" onPointerDown={e => down(e, c, 'start')} />
            <i className="pc-tl-h r" onPointerDown={e => down(e, c, 'end')} />
          </>}
        </span>
      ))}
      <span className="pc-tl-head" style={{ left: pct(t) }} />
      <span className="pc-tl-time tiny">{fmtTime(t)} / {fmtTime(duration)}</span>
    </div>
  )
}

/** Détail du moment choisi : ±20 s autour, mots visibles, coupes du dérush (appliquées en plein, les autres en clair),
 *  bornes au dixième (glisser ou boutons). */
export function Detail({ clip, words, t, onBounds, onSeek }: {
  clip: Draft; words: Word[]; t: number; onBounds: (id: string, s: number, e: number) => void; onSeek: (t: number) => void
}) {
  const from = Math.max(0, clip.start - DETAIL_PAD), to = clip.end + DETAIL_PAD
  const span = to - from
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(360)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(() => setWidth(el.getBoundingClientRect().width || 360))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const shown = useMemo(() => visibleWords(words, from, to, width), [words, from, to, width])
  const drag = useRef<{ kind: 'start' | 'end'; x0: number; v0: number } | null>(null)
  const pct = (v: number) => `${((v - from) / span) * 100}%`
  const on = isDerushOn(clip)
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d) return
    const v = d.v0 + pxToTime(e.clientX - d.x0, box.current?.getBoundingClientRect().width ?? 0, span)
    if (d.kind === 'start') onBounds(clip.id, v, clip.end); else onBounds(clip.id, clip.start, v)
  }
  const up = () => {
    if (drag.current) onBounds(clip.id, snapTime(clip.start, words, 'start', 0.4), snapTime(clip.end, words, 'end', 0.4))
    drag.current = null
  }
  const step = (kind: 'start' | 'end', d: number) => kind === 'start' ? onBounds(clip.id, clip.start + d, clip.end) : onBounds(clip.id, clip.start, clip.end + d)
  return (
    <div className="col" style={{ gap: 6 }}>
      <div className="pc-dt" ref={box} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
           onPointerDown={e => { const el = box.current; if (!el) return; const r = el.getBoundingClientRect(); onSeek(from + (e.clientX - r.left) / r.width * span) }}>
        {shown.map(([w, s], i) => <span key={i} className="pc-dt-w" style={{ left: pct(s) }}>{w}</span>)}
        <span className="pc-dt-sel" style={{ left: pct(clip.start), width: pct(clip.end - clip.start + from) }} />
        {(clip.cuts || []).map((c, i) => (
          <span key={`cut${i}`} className={`pc-dt-cut${c.active && on ? ' on' : ''}`} style={{ left: pct(c.start), width: pct(c.end - c.start + from) }} />
        ))}
        <i className="pc-dt-h" style={{ left: pct(clip.start) }}
           onPointerDown={e => { e.stopPropagation(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); drag.current = { kind: 'start', x0: e.clientX, v0: clip.start } }} />
        <i className="pc-dt-h" style={{ left: pct(clip.end) }}
           onPointerDown={e => { e.stopPropagation(); (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); drag.current = { kind: 'end', x0: e.clientX, v0: clip.end } }} />
        {t >= from && t <= to && <span className="pc-tl-head" style={{ left: pct(t) }} />}
      </div>
      <div className="pc-dt-steps">
        <span className="tiny muted">Début</span>
        <button type="button" className="btn btn-sm" onClick={() => step('start', -1)}>−1 s</button>
        <button type="button" className="btn btn-sm" onClick={() => step('start', 1)}>+1 s</button>
        <span className="tiny muted" style={{ marginLeft: 'auto' }}>Fin</span>
        <button type="button" className="btn btn-sm" onClick={() => step('end', -1)}>−1 s</button>
        <button type="button" className="btn btn-sm" onClick={() => step('end', 1)}>+1 s</button>
      </div>
    </div>
  )
}
