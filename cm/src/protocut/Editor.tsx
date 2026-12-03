// Proto Cut : éditeur avant rendu (projet « À valider »). Rien n'est rendu tant qu'on n'a pas validé : tout se règle sur
// un aperçu instantané (copie légère de la vidéo, proxy.mp4).
// - Frise de toute la vidéo (courbe d'audience, moments en bandes) + frise de détail du moment choisi (±20 s) : on étire,
//   on déplace, on calé sur les mots ; « Ajouter ici » crée un moment à l'instant courant.
// - Aperçu 9:16 dessiné en direct (canvas) avec l'accroche, les sous-titres mot à mot et les zones des applis.
// - Cadrage : visage (auto, au rendu), cadre fixe (on fait glisser le cadre sur l'image), cible (on touche la personne ou
//   l'objet : suivi au rendu), fond flou, ou calques (Compose.tsx : modèles, zones prises et posées, suivi, effets, IA).
// Enregistré tout seul (PUT /draft) ; « Créer les clips » valide et lance le rendu.
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react'
import { BoxEditor, ComposePanel, TEMPLATES_FALLBACK, drawComposition, fitSrc, newLayer, srcAspect, srcAt } from './Compose'
import { Icon, Msg, Seg } from '../components/ui'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Clip, Composition, Job, Layout, Style } from './api'
import {
  SAFE_ZONES, STYLE_LABEL, captionAt, captionHits, cropFrac, fmtTime, heatmapPath, snapTime, type Platform9x16, type Word,
} from './logic'

type Draft = Clip
const EDIT_LAYOUTS: [Layout, string][] = [['auto', 'Visage'], ['fixed', 'Cadre fixe'], ['track', 'Cible'], ['blur', 'Fond flou'], ['compose', 'Calques']]
const MIN_LEN = 3, MAX_LEN = 180
const SAFE_KEY = 'pc.safe'

const payload = (c: Draft) => ({
  id: c.id, start: c.start, end: c.end, title: c.title, hook: c.hook, caption: c.caption, hashtags: c.hashtags,
  style: c.style, layout: c.layout, crop_x: c.crop_x, target: c.target, sub_bottom: c.sub_bottom, hook_top: c.hook_top,
  composition: c.composition ?? undefined,
  reason: c.reason, score: c.score ?? undefined,
})

export default function Editor({ job, onJob, defaults }: {
  job: Job; onJob: (j: Job) => void; defaults: { sub_bottom: number; sub_side: number; hook_top: number }
}) {
  const run = useAdmin()
  const duration = job.source.duration || job.media?.duration || 0
  const ratio = job.media ? job.media.width / job.media.height : 16 / 9
  const [clips, setClips] = useState<Draft[]>(() => job.clips.map(c => ({ ...c })))
  const [sel, setSel] = useState<string | null>(job.clips[0]?.id || null)
  const [words, setWords] = useState<Word[]>([])
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [saved, setSaved] = useState<'ok' | 'saving' | 'dirty' | 'error'>('ok')
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const [safe, setSafe] = useState<Platform9x16[]>(() => { try { return JSON.parse(localStorage.getItem(SAFE_KEY) || '["tiktok"]') } catch { return ['tiktok'] } })
  useEffect(() => { try { localStorage.setItem(SAFE_KEY, JSON.stringify(safe)) } catch { /* privé */ } }, [safe])
  const video = useRef<HTMLVideoElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const loopTo = useRef<number | null>(null)

  useEffect(() => { run(() => api.getWords(job.id)).then(r => setWords(r.words)).catch(() => {}) }, [run, job.id])
  const clip = clips.find(c => c.id === sel) || null
  const [templates, setTemplates] = useState(TEMPLATES_FALLBACK)
  useEffect(() => { run(() => api.templates()).then(r => r.items.length && setTemplates(r.items)).catch(() => {}) }, [run])
  const [layerSel, setLayerSel] = useState<string | null>(null)
  const [drawing, setDrawing] = useState(false)
  const composing = clip?.layout === 'compose'
  useEffect(() => { setDrawing(false); { const ls = clip?.composition?.layers || []; setLayerSel(ls[ls.length - 1]?.id || null) } }, [sel]) // eslint-disable-line react-hooks/exhaustive-deps
  const setComposition = (c: Composition) => clip && update(clip.id, { composition: c, layout: 'compose' })
  const clipsRef = useRef(clips)
  clipsRef.current = clips
  const flush = useCallback(async () => { await run(() => api.saveDraft(job.id, clipsRef.current.map(payload))) }, [run, job.id])

  // ---- enregistrement automatique
  const first = useRef(true)
  useEffect(() => {
    if (first.current) { first.current = false; return }
    setSaved('dirty')
    const id = setTimeout(() => {
      setSaved('saving')
      run(() => api.saveDraft(job.id, clips.map(payload))).then(() => setSaved('ok')).catch(e => { setSaved('error'); setErr(errorText(e)) })
    }, 1200)
    return () => clearTimeout(id)
  }, [clips]) // eslint-disable-line react-hooks/exhaustive-deps

  const update = (id: string, patch: Partial<Draft>) => setClips(cs => cs.map(c => c.id === id ? { ...c, ...patch } : c))
  const setBounds = (id: string, start: number, end: number) => {
    start = Math.max(0, Math.min(start, duration - MIN_LEN))
    end = Math.min(duration || end, Math.max(end, start + MIN_LEN))
    if (end - start > MAX_LEN) end = start + MAX_LEN
    update(id, { start: Math.round(start * 100) / 100, end: Math.round(end * 100) / 100 })
  }

  // ---- lecture
  const seek = (time: number) => { const v = video.current; if (v) v.currentTime = Math.max(0, Math.min(time, duration)); setT(time) }
  const playClip = (c: Draft) => {
    const v = video.current
    if (!v) return
    if (playing) { v.pause(); return }
    v.currentTime = c.start; loopTo.current = c.end; v.play().catch(() => {})
  }
  useEffect(() => {
    const v = video.current
    if (!v) return
    const tick = () => {
      setT(v.currentTime)
      if (loopTo.current != null && v.currentTime >= loopTo.current) { v.pause(); loopTo.current = null }
    }
    const onPlay = () => setPlaying(true), onPause = () => setPlaying(false)
    v.addEventListener('timeupdate', tick); v.addEventListener('seeked', tick); v.addEventListener('play', onPlay); v.addEventListener('pause', onPause)
    return () => { v.removeEventListener('timeupdate', tick); v.removeEventListener('seeked', tick); v.removeEventListener('play', onPlay); v.removeEventListener('pause', onPause) }
  }, [])

  // ---- aperçu 9:16 (canvas)
  const frac = cropFrac(ratio)
  const centerX = (c: Draft | null) => !c ? 0.5 : c.layout === 'fixed' ? (c.crop_x ?? 0.5) : c.layout === 'track' && c.target ? c.target.x
    : c.layout === 'left' ? 0.3 : c.layout === 'right' ? 0.7 : 0.5
  useEffect(() => {
    let raf = 0
    const draw = () => {
      const v = video.current, cv = canvas.current
      if (v && cv && v.readyState >= 2) {
        const ctx = cv.getContext('2d')!
        const vw = v.videoWidth, vh = v.videoHeight
        ctx.fillStyle = '#000'; ctx.fillRect(0, 0, cv.width, cv.height)
        if (clip?.layout === 'compose' && clip.composition) {
          drawComposition(ctx, v, clip.composition, v.currentTime, clip.start, clip.end - clip.start, cv.width, cv.height)
        } else if (clip?.layout === 'blur' || ratio < 0.75) {
          const h = cv.width / (vw / vh)
          ctx.filter = 'blur(12px) brightness(0.8)'; ctx.drawImage(v, 0, 0, vw, vh, -cv.height * 0.4, 0, cv.height * (vw / vh), cv.height); ctx.filter = 'none'
          ctx.drawImage(v, 0, 0, vw, vh, 0, (cv.height - h) / 2, cv.width, h)
        } else {
          const sw = vh * 9 / 16
          const half = frac / 2
          const cx = Math.min(Math.max(centerX(clip), half), 1 - half)
          ctx.drawImage(v, cx * vw - sw / 2, 0, sw, vh, 0, 0, cv.width, cv.height)
        }
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [clip, ratio, frac]) // eslint-disable-line react-hooks/exhaustive-deps

  const inClip = clip && t >= clip.start - 0.05 && t <= clip.end + 0.05
  const cap = inClip ? captionAt(words, t, clip!.style === 'pop' ? 2 : clip!.style === 'sobre' ? 6 : 3) : null
  const subBottom = clip?.sub_bottom ?? defaults.sub_bottom
  const hookTop = clip?.hook_top ?? defaults.hook_top
  const hits = safe.filter(p => captionHits(subBottom, defaults.sub_side, p))

  // ---- cadrage sur l'image 16:9 : glisser le cadre (fixe) ou toucher la cible
  const frame = useRef<HTMLDivElement>(null)
  const pointOnFrame = (e: RPointerEvent) => {
    const r = frame.current!.getBoundingClientRect()
    return { x: Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y: Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1) }
  }
  const onFramePointer = (e: RPointerEvent, kind: 'down' | 'move') => {
    if (!clip || composing || (kind === 'move' && e.buttons === 0)) return
    const p = pointOnFrame(e)
    if (clip.layout === 'fixed') { if (kind === 'down') (e.target as HTMLElement).setPointerCapture?.(e.pointerId); update(clip.id, { crop_x: Math.round(p.x * 1000) / 1000 }) }
    else if (clip.layout === 'track' && kind === 'down') update(clip.id, { target: { t: Math.round(t * 100) / 100, x: p.x, y: p.y, w: 0.18, h: 0.3 } })
  }

  // ---- ajouter / retirer
  const add = () => {
    const start = snapTime(Math.max(0, Math.min(t, duration - 30)), words, 'start')
    const ids = clips.map(c => Number(c.id.slice(1))).filter(n => !isNaN(n))
    const c: Draft = { id: `c${Math.max(0, ...ids) + 1}`, start, end: Math.min(duration, start + 30), title: 'Moment', hook: '', reason: 'Ajouté à la main',
      score: null, caption: '', hashtags: [], status: 'draft', style: (job.options.style || 'karaoke') as Style, layout: (job.options.layout || 'auto') as Layout }
    setClips(cs => [...cs, c].sort((a, b) => a.start - b.start)); setSel(c.id)
  }
  const remove = (id: string) => { setClips(cs => cs.filter(c => c.id !== id)); if (sel === id) setSel(null) }

  const validate = async () => {
    setSending(true); setErr('')
    try { onJob(await run(() => api.finalize(job.id, clips.map(payload)))) } catch (e) { setErr(errorText(e)); setSending(false) }
  }

  return (
    <section className="col pc-editor" style={{ gap: 12 }} aria-label="Éditeur des moments">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h2 className="pc-h2">Ajuster les moments</h2>
        <span className="tiny muted">{saved === 'saving' ? 'Enregistrement…' : saved === 'dirty' ? 'Modifié' : saved === 'error' ? 'Non enregistré' : 'Enregistré'}</span>
      </div>
      {err && <Msg kind="err">{err}</Msg>}

      <div className="pc-ed-views">
        <div className="pc-ed-frame" ref={frame}
             onPointerDown={e => onFramePointer(e, 'down')} onPointerMove={e => onFramePointer(e, 'move')}>
          <video ref={video} src={api.proxyUrl(job.id)} playsInline preload="auto" />
          {clip && !composing && clip.layout !== 'blur' && ratio >= 0.75 && (
            <span className={`pc-ed-crop${clip.layout === 'fixed' ? ' drag' : ''}`}
                  style={{ left: `${(Math.min(Math.max(centerX(clip), frac / 2), 1 - frac / 2) - frac / 2) * 100}%`, width: `${frac * 100}%` }} />
          )}
          {clip?.layout === 'track' && clip.target && (
            <span className="pc-ed-target" style={{ left: `${clip.target.x * 100}%`, top: `${clip.target.y * 100}%` }} title={`Cible à ${fmtTime(clip.target.t)}`} />
          )}
          {clip?.layout === 'track' && !clip.target && <span className="pc-ed-hint">Touchez la personne ou l’objet à suivre</span>}
          {clip?.layout === 'fixed' && <span className="pc-ed-hint">Faites glisser le cadre</span>}
          {composing && clip!.composition && (
            <BoxEditor tone="src" selected={layerSel} onSelect={setLayerSel}
                       boxes={clip!.composition.layers.map(l => ({ id: l.id, box: srcAt(l, t), label: l.name, shape: l.shape, aspect: srcAspect(l.dst, ratio) }))}
                       onChange={(id, box) => setComposition({ ...clip!.composition!, layers: clip!.composition!.layers.map(l => l.id === id
                         ? { ...l, src: box, track: l.track ? { ...l.track, points: l.track.points.map(([pt, px, py]) => [pt, px + (box.x - srcAt(l, t).x) + (box.w - l.src.w) / 2, py + (box.y - srcAt(l, t).y) + (box.h - l.src.h) / 2] as [number, number, number]) } : null }
                         : l) })}
                       onDraw={drawing ? box => {
                         const comp = clip!.composition!
                         const l = newLayer(box, ratio, comp.layers.length + 1)
                         setComposition({ ...comp, layers: [...comp.layers, l] }); setLayerSel(l.id); setDrawing(false)
                       } : undefined} />
          )}
          {composing && drawing && <span className="pc-ed-hint">Tracez la zone à prendre</span>}
        </div>
        <div className="pc-ed-preview">
          <canvas ref={canvas} width={270} height={480} aria-label="Aperçu 9:16" />
          {inClip && clip!.hook && t - clip!.start < 3.2 && <span className="pc-ed-hook" style={{ top: `${hookTop * 100}%` }}>{clip!.hook}</span>}
          {cap && (
            <span className={`pc-ed-cap pc-style-${clip!.style || 'karaoke'}`} style={{ bottom: `${(1 - subBottom) * 100}%`, left: `${defaults.sub_side * 100}%`, right: `${defaults.sub_side * 100}%` }}>
              {cap.text.map((w, i) => <span key={i} className={i === cap.active ? 'on' : ''}>{clip!.style === 'sobre' ? w : w.toUpperCase()} </span>)}
            </span>
          )}
          {composing && clip!.composition && layerSel && (
            <BoxEditor tone="dst" selected={layerSel} onSelect={setLayerSel}
                       boxes={clip!.composition.layers.filter(l => l.id === layerSel).map(l => ({ id: l.id, box: l.dst, label: 'Place', shape: l.shape }))}
                       onChange={(id, box) => setComposition({ ...clip!.composition!, layers: clip!.composition!.layers.map(l => l.id === id ? { ...l, dst: box, src: l.track ? l.src : fitSrc(l.src, box, ratio) } : l) })} />
          )}
          {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
            <span key={`${p}${i}`} className={`pc-safe pc-safe-${p}`} style={{ left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` }} />
          )))}
        </div>
      </div>

      <div className="row" style={{ gap: 6 }}>
        {(Object.keys(SAFE_ZONES) as Platform9x16[]).map(p => (
          <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                  onClick={() => setSafe(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])}>Zones {SAFE_ZONES[p].label}</button>
        ))}
        {hits.length > 0 && <Pill tone="warn" dot>Sous-titres sous l’interface {hits.map(p => SAFE_ZONES[p].label).join(', ')}</Pill>}
      </div>

      <Timeline duration={duration} clips={clips} sel={sel} t={t} heatmap={job.source.heatmap || []} words={words}
                onSelect={id => { setSel(id); const c = clips.find(x => x.id === id); if (c) seek(c.start) }}
                onSeek={seek} onBounds={setBounds} />
      {clip && <Detail clip={clip} words={words} t={t} onBounds={setBounds} onSeek={seek} />}

      <div className="pc-ed-chips">
        {clips.map((c, i) => (
          <button key={c.id} type="button" className="chip" aria-pressed={c.id === sel} onClick={() => { setSel(c.id); seek(c.start) }}>
            #{i + 1} · {Math.round(c.end - c.start)} s
          </button>
        ))}
        <button type="button" className="chip" onClick={add}><Icon name="plus" size={15} />Ajouter ici ({fmtTime(t)})</button>
      </div>

      {clip && (
        <div className="card col" style={{ gap: 12 }}>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => playClip(clip)}><Icon name={playing ? 'close' : 'video'} size={15} />{playing ? 'Pause' : 'Lire le moment'}</button>
            <span className="small">{fmtTime(clip.start, true)} → {fmtTime(clip.end, true)} · <b>{(clip.end - clip.start).toFixed(1)} s</b></span>
            <button type="button" className="btn btn-sm btn-ghost btn-danger" style={{ marginLeft: 'auto' }} onClick={() => remove(clip.id)}><Icon name="trash" size={15} />Retirer</button>
          </div>
          <label className="field">Accroche (3 premières secondes)
            <input className="input" maxLength={90} value={clip.hook} onChange={e => update(clip.id, { hook: e.target.value })} />
          </label>
          <label className="field">Titre
            <input className="input" maxLength={120} value={clip.title} onChange={e => update(clip.id, { title: e.target.value })} />
          </label>
          <div className="field">Cadrage 9:16
            <Seg<Layout> label="Cadrage" value={(['auto', 'fixed', 'track', 'blur', 'compose'].includes(clip.layout || '') ? clip.layout : 'auto') as Layout}
                         options={EDIT_LAYOUTS} onChange={layout => update(clip.id, { layout, ...(layout === 'fixed' && clip.crop_x == null ? { crop_x: 0.5 } : {}) })} />
            <span className="field-hint">{clip.layout === 'track' ? 'Touchez la cible sur l’image : elle est suivie sur tout le moment, au rendu.'
              : clip.layout === 'fixed' ? 'Faites glisser le cadre sur l’image.' : clip.layout === 'blur' ? 'Vidéo entière sur un fond flou.'
              : clip.layout === 'compose' ? 'Zones de la vidéo empilées : déplacez la zone prise sur l’image de gauche et sa place sur l’aperçu.' : 'Le cadre suit le visage, au rendu.'}</span>
          </div>
          {composing && (
            <ComposePanel jobId={job.id} clip={clip} ratio={ratio} t={t} templates={templates} layerSel={layerSel} onLayerSel={setLayerSel}
                          onChange={setComposition} flush={flush} drawing={drawing} onDrawing={setDrawing} />
          )}
          <div className="field">Sous-titres
            <Seg<Style> label="Style des sous-titres" value={(clip.style || 'karaoke') as Style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => update(clip.id, { style })} />
          </div>
          <label className="field">Hauteur des sous-titres <span className="field-hint">{Math.round(subBottom * 100)} % depuis le haut</span>
            <input type="range" min={0.4} max={0.95} step={0.01} value={subBottom} onChange={e => update(clip.id, { sub_bottom: Number(e.target.value) })} />
          </label>
          <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={() => setClips(cs => cs.map(c => ({ ...c, sub_bottom: clip.sub_bottom, style: clip.style, layout: clip.layout === 'track' ? c.layout : clip.layout, crop_x: clip.layout === 'fixed' ? clip.crop_x : c.crop_x,
              // Calques : même mise en page, sans les suivis ni les fenêtres (propres à ce moment).
              composition: clip.layout === 'compose' && clip.composition && c.id !== clip.id
                ? { ...clip.composition, layers: clip.composition.layers.map(l => ({ ...l, track: null, start: null, end: null })) } : c.composition })))}>
              Même style, cadrage et sous-titres pour tous
            </button>
          </div>
        </div>
      )}

      <div className="pc-ed-go">
        <button type="button" className="btn btn-primary btn-block btn-lg" disabled={sending || !clips.length} onClick={validate}>
          <Icon name="bolt" />{sending ? 'Envoi…' : `Créer ${clips.length > 1 ? `les ${clips.length} clips` : 'le clip'}`}
        </button>
        <span className="tiny muted">Le rendu ne commence qu’ici ; une notification te prévient quand les clips sont prêts.</span>
      </div>
    </section>
  )
}

/** Frise de toute la vidéo : courbe d'audience, moments en bandes (étirer par les bords, déplacer par le milieu). */
function Timeline({ duration, clips, sel, t, heatmap, words, onSelect, onSeek, onBounds }: {
  duration: number; clips: Draft[]; sel: string | null; t: number; heatmap: [number, number, number][]; words: Word[]
  onSelect: (id: string) => void; onSeek: (t: number) => void; onBounds: (id: string, s: number, e: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const drag = useRef<{ id: string; kind: 'start' | 'end' | 'move'; x0: number; s0: number; e0: number; moved: boolean } | null>(null)
  const toT = useCallback((dx: number) => dx / (box.current?.getBoundingClientRect().width || 1) * duration, [duration])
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
    const dt = toT(e.clientX - d.x0)
    if (d.kind === 'start') onBounds(d.id, d.s0 + dt, d.e0)
    else if (d.kind === 'end') onBounds(d.id, d.s0, d.e0 + dt)
    else onBounds(d.id, d.s0 + dt, d.e0 + dt)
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
         onPointerDown={e => { const r = box.current!.getBoundingClientRect(); onSeek((e.clientX - r.left) / r.width * duration) }}>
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

/** Détail du moment choisi : ±20 s autour, mots visibles, bornes au dixième (glisser ou boutons). */
function Detail({ clip, words, t, onBounds, onSeek }: {
  clip: Draft; words: Word[]; t: number; onBounds: (id: string, s: number, e: number) => void; onSeek: (t: number) => void
}) {
  const pad = 20
  const from = Math.max(0, clip.start - pad), to = clip.end + pad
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
  // Mots lisibles seulement : on saute ceux qui tomberaient à moins de ~44 px du précédent sur la même ligne.
  const shown = useMemo(() => {
    const out: Word[] = []
    let lastPx = -1e9
    for (const w of words) {
      if (w[2] <= from || w[1] >= to) continue
      const px = (w[1] - from) / span * width
      if (px - lastPx >= 44) { out.push(w); lastPx = px }
    }
    return out
  }, [words, from, to, span, width])
  const drag = useRef<{ kind: 'start' | 'end'; x0: number; v0: number } | null>(null)
  const pct = (v: number) => `${((v - from) / span) * 100}%`
  const move = (e: RPointerEvent) => {
    const d = drag.current
    if (!d) return
    const v = d.v0 + (e.clientX - d.x0) / (box.current?.getBoundingClientRect().width || 1) * span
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
           onPointerDown={e => { const r = box.current!.getBoundingClientRect(); onSeek(from + (e.clientX - r.left) / r.width * span) }}>
        {shown.map(([w, s], i) => <span key={i} className="pc-dt-w" style={{ left: pct(s) }}>{w}</span>)}
        <span className="pc-dt-sel" style={{ left: pct(clip.start), width: pct(clip.end - clip.start + from) }} />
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
