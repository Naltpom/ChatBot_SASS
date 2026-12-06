// Proto Cut : le studio (projet « À valider », ou terminé en lecture). Un clip à la fois, comme une revue :
// - en haut, la bande des clips (‹ › et glisser sur l'aperçu pour passer de l'un à l'autre) avec leur état ;
// - à gauche (en haut sur téléphone), l'aperçu 9:16 dessiné en direct (ou le clip créé), les notes et la barre d'action du
//   clip : Valider ce clip (créé tout de suite, on passe au suivant), Monter avec l'IA (consigne possible), Supprimer ;
// - à droite (en dessous sur téléphone), les onglets Montage (cadrage, calques, zones), Moment (frises, dérush), Texte (accroche,
//   sous-titres, légende, textes par plateforme de l'IA) et Analyse (notes, réseaux, vues estimées, conseils, réglages
//   choisis par l'IA) ; relecture, miniature et programmation automatique sous l'aperçu.
// Tout s'enregistre seul (PUT /draft) ; un clip validé est rendu en arrière-plan (POST /clips/{id}/validate) pendant qu'on
// passe aux suivants. Le serveur décide des statuts : un clip validé ne bouge plus tant qu'il est en création.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react'
import { confirmDialog } from '../components/confirm'
import { Icon, Msg, Seg, Sheet } from '../components/ui'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Candidate, Clip, Composition, Job, Layout, Style, Tone } from './api'
import { BoxEditor, ComposePanel, drawFrame, type Drawing } from './Compose'
import { SAFE_ZONES, STYLE_LABEL, captionAt, captionHits, costUsd, cropFrac, fmtCount, fmtTime, fmtUsd, type Platform9x16, type Word } from '../core/clip.ts'
import {
  TEMPLATES_FALLBACK, cropBox, fitSrc, lassoLayer, newLayer, screenFrame, srcAspect, srcAt, trackPatch,
} from '../core/clip-compose.ts'
import {
  CLIP_STATE, EDIT_LAYOUTS, HASHTAGS_TIKTOK, HOOK_SECONDS, IDEAS, LOCKED, PLATFORM, SUB, adviceOf, applyPatch, bestPlatform,
  captionGroupSize, clampBounds, durationHint, editLayout, mergeServerClips, montageChecks, montageScore, newMoment, nextClipId,
  nextDraft, parseHashtags, payload, platformsByFit, sameSubStyleForAll, scoreToneStrict,
} from '../core/clip-editor.ts'
import { PUBLICATION_MARK, publicationLine, publicationPill, publicationShown } from '../core/clip-jobs.ts'
import { activeSpans, finalDuration, skipTarget } from '../core/clip-derush.ts'
import { DerushPanel } from './Derush'
import { Detail, Timeline } from './Moments'
import { AiClipStatus, AiSettingsList, PlatformTexts, ScheduleButton } from './parts'
import ScheduleSheet from './Schedule'
import { useChanged, useChangedOrMount } from '../hooks'

type Draft = Clip
type Tab = 'montage' | 'moment' | 'texte' | 'analyse'
const SAFE_KEY = 'pc.safe'
const clipState = (c: Clip): { label: string; tone: Tone } => CLIP_STATE[c.status] ?? { label: c.status, tone: 'muted' }
const fill = (text: string, vars: Record<string, string | number>) => text.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)
const fmtWhen = (iso: string) => new Date(iso).toLocaleString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export default function Editor({ job, onJob, defaults }: {
  job: Job; onJob: (j: Job) => void; defaults: { sub_bottom: number; sub_side: number; hook_top: number }
}) {
  const run = useAdmin()
  const readOnly = job.status !== 'review'
  const duration = job.source.duration || job.media?.duration || 0
  const ratio = job.media ? job.media.width / job.media.height : 16 / 9
  const [clips, setClips] = useState<Draft[]>(() => job.clips.map(c => ({ ...c })))
  const firstTodo = job.clips.find(c => c.status === 'draft') || job.clips[0]
  const [sel, setSel] = useState<string | null>(firstTodo?.id || null)
  const [tab, setTab] = useState<Tab>('montage')
  const [words, setWords] = useState<Word[]>([])
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [saved, setSaved] = useState<'ok' | 'saving' | 'dirty' | 'error'>('ok')
  const [err, setErr] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState<'' | 'validate' | 'all' | 'reopen'>('')
  const [aiOpen, setAiOpen] = useState(false)
  const [seriesOpen, setSeriesOpen] = useState(false)
  const [showRender, setShowRender] = useState(true)
  const [safe, setSafe] = useState<Platform9x16[]>(() => { try { return JSON.parse(localStorage.getItem(SAFE_KEY) || '["tiktok"]') } catch { return ['tiktok'] } })
  useEffect(() => { try { localStorage.setItem(SAFE_KEY, JSON.stringify(safe)) } catch { /* privé */ } }, [safe])
  const video = useRef<HTMLVideoElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const loopTo = useRef<number | null>(null)

  useEffect(() => { run(() => api.getWords(job.id)).then(r => setWords(r.words)).catch(() => {}) }, [run, job.id])
  const idx = Math.max(0, clips.findIndex(c => c.id === sel))
  const clip = clips[idx] || null
  const locked = !!clip && LOCKED.has(clip.status)
  const editable = !readOnly && !!clip && !locked
  const [templates, setTemplates] = useState(TEMPLATES_FALLBACK)
  useEffect(() => { run(() => api.templates()).then(r => r.items.length && setTemplates(r.items)).catch(() => {}) }, [run])
  const [layerSel, setLayerSel] = useState<string | null>(null)
  const [drawing, setDrawing] = useState<Drawing>(false)
  const [candidates, setCandidates] = useState<Candidate[] | null>(null)
  const composing = clip?.layout === 'compose'

  // ---- réponses du serveur (rendu clip par clip, notes) : on reprend ses champs, pas les réglages en cours
  const deleted = useRef(new Set<string>())    // clips retirés ici : une réponse plus ancienne ne les ramène pas
  useEffect(() => { setClips(local => mergeServerClips(local, job.clips, deleted.current)) }, [job])

  // ---- enregistrement automatique (seulement après une modification de l'utilisateur)
  const [rev, setRev] = useState(0)
  const clipsRef = useRef(clips)
  useLayoutEffect(() => { clipsRef.current = clips })
  const revChanged = useChanged(rev)
  if (revChanged && rev && !readOnly) setSaved('dirty')
  useEffect(() => {
    if (!rev || readOnly) return
    const id = setTimeout(() => {
      setSaved('saving')
      // La réponse porte les notes recalculées (montage, vues estimées) : reprises sans toucher aux réglages en cours.
      run(() => api.saveDraft(job.id, clipsRef.current.map(payload))).then(j => { setSaved('ok'); onJob(j) }).catch(e => { setSaved('error'); setErr(errorText(e)) })
    }, 1000)
    return () => clearTimeout(id)
  }, [rev]) // eslint-disable-line react-hooks/exhaustive-deps -- enregistré sur rev seul (modification de l'utilisateur) ; job.id, onJob, readOnly et run sont lus à ce moment
  const flush = useCallback(async () => { if (!readOnly) await run(() => api.saveDraft(job.id, clipsRef.current.map(payload))) }, [run, job.id, readOnly])

  const edit = (fn: (cs: Draft[]) => Draft[]) => { if (readOnly) return; setClips(fn); setRev(r => r + 1) }
  const update = (id: string, patch: Partial<Draft>) => edit(cs => cs.map(c => c.id === id ? applyPatch(c, patch) : c))
  const setBounds = (id: string, start: number, end: number) => {
    const [s, e] = clampBounds(start, end, duration)
    update(id, { start: s, end: e })
  }
  const setComposition = (c: Composition) => clip && update(clip.id, { composition: c, layout: 'compose' })

  // ---- navigation
  const go = useCallback((i: number) => {
    const c = clipsRef.current[(i + clipsRef.current.length) % Math.max(clipsRef.current.length, 1)]
    if (!c) return
    setSel(c.id); setNote(''); setErr('')
    const v = video.current
    if (v) { v.pause(); v.currentTime = c.start }
    setT(c.start); loopTo.current = null
  }, [])
  const selChanged = useChangedOrMount(sel)
  if (selChanged) { setDrawing(false); setCandidates(null); setShowRender(true); const ls = clip?.composition?.layers || []; setLayerSel(ls.at(-1)?.id || null) }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement
      if (el.closest('input, textarea, select, [contenteditable]') || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'ArrowRight') { go(idx + 1); e.preventDefault() }
      else if (e.key === 'ArrowLeft') { go(idx - 1); e.preventDefault() }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [go, idx])
  const swipe = useRef<{ x: number; y: number } | null>(null)
  const onSwipeStart = (e: RPointerEvent) => { swipe.current = { x: e.clientX, y: e.clientY } }
  const onSwipeEnd = (e: RPointerEvent) => {
    const s = swipe.current
    swipe.current = null
    if (!s) return
    const dx = e.clientX - s.x, dy = e.clientY - s.y
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) go(idx + (dx < 0 ? 1 : -1))
  }

  // ---- lecture
  const seek = (time: number) => { const v = video.current; if (v) v.currentTime = Math.max(0, Math.min(time, duration)); setT(time) }
  const togglePlay = () => {
    const v = video.current
    if (!v || !clip) return
    if (!v.paused) { v.pause(); return }
    if (v.currentTime < clip.start - 0.05 || v.currentTime >= clip.end - 0.1) v.currentTime = clip.start
    loopTo.current = clip.end; v.play().catch(() => {})
  }
  useEffect(() => {
    const v = video.current
    if (!v) return
    const tick = () => {
      setT(v.currentTime)
      if (loopTo.current != null && v.currentTime >= loopTo.current) { v.pause(); loopTo.current = null }
    }
    const onPlay = () => setPlaying(true), onPause = () => setPlaying(false)
    const onMeta = () => { const c = clipsRef.current.find(x => x.id === sel); if (c && v.currentTime < 0.01) { v.currentTime = c.start; setT(c.start) } }
    v.addEventListener('timeupdate', tick); v.addEventListener('seeked', tick); v.addEventListener('play', onPlay); v.addEventListener('pause', onPause); v.addEventListener('loadedmetadata', onMeta)
    return () => { v.removeEventListener('timeupdate', tick); v.removeEventListener('seeked', tick); v.removeEventListener('play', onPlay); v.removeEventListener('pause', onPause); v.removeEventListener('loadedmetadata', onMeta) }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- src fixe (Editor remonté par job.id) : écouteurs posés au montage sans relance, si la vidéo est rendue ; onMeta ne sert qu'à son premier chargement, avec le clip choisi à l'ouverture

  // ---- aperçu 9:16 (canvas), même image que le rendu
  const frac = cropFrac(ratio)
  const rendered = !!clip && clip.status === 'done' && showRender
  useEffect(() => {
    let raf = 0
    const spans = clip ? activeSpans(clip) : []
    const draw = () => {
      const v = video.current, cv = canvas.current
      // Vérifié à chaque image : `timeupdate` peut ne passer que toutes les 250 ms, l'aperçu resterait trop longtemps dans une coupe.
      const skip = v && !v.paused && loopTo.current != null && !rendered ? skipTarget(v.currentTime, spans) : null
      if (v && skip != null) v.currentTime = skip
      if (v && cv && clip && v.readyState >= 2 && !rendered) {
        const ctx = cv.getContext('2d')
        if (ctx) {
          ctx.fillStyle = '#000'; ctx.fillRect(0, 0, cv.width, cv.height)
          drawFrame(ctx, v, screenFrame(clip, v.currentTime, v.videoWidth, v.videoHeight, cv.width, cv.height))
        }
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [clip, rendered])

  const inClip = clip && t >= clip.start - 0.05 && t <= clip.end + 0.05
  const cap = inClip ? captionAt(words, t, captionGroupSize(clip.style)) : null
  const subBottom = clip?.sub_bottom ?? defaults.sub_bottom
  const hookTop = clip?.hook_top ?? defaults.hook_top
  const hits = safe.filter(p => captionHits(subBottom, defaults.sub_side, p))

  // ---- cadrage sur l'image source : glisser le cadre (fixe) ou toucher la cible
  const frame = useRef<HTMLDivElement>(null)
  const onFramePointer = (e: RPointerEvent, kind: 'down' | 'move') => {
    if (!clip || !editable || composing || (kind === 'move' && e.buttons === 0)) return
    const el = frame.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const p = { x: Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y: Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1) }
    if (clip.layout === 'fixed') { if (kind === 'down') (e.target as HTMLElement).setPointerCapture?.(e.pointerId); update(clip.id, { crop_x: Math.round(p.x * 1000) / 1000 }) }
    else if (clip.layout === 'track' && kind === 'down') update(clip.id, { target: { t: Math.round(t * 100) / 100, x: p.x, y: p.y, w: 0.18, h: 0.3 } })
  }

  // ---- ajouter / retirer / valider
  const add = () => {
    const c = newMoment(t, duration, words, job.options, nextClipId(clips))
    edit(cs => [...cs, c].sort((a, b) => a.start - b.start)); setSel(c.id); setTab('moment')
  }
  const remove = async () => {
    if (!clip || !await confirmDialog({ message: `Supprimer le clip « ${clip.title || 'Moment'} » ?`, confirmLabel: 'Supprimer', cancelLabel: 'Garder', danger: true })) return
    const next = clips[idx + 1] || clips[idx - 1]
    deleted.current.add(clip.id)
    edit(cs => cs.filter(c => c.id !== clip.id)); setSel(next?.id || null)
  }
  const validate = async () => {
    if (!clip) return
    setBusy('validate'); setErr(''); setNote('')
    try {
      const j = await run(() => api.validateClip(job.id, clip.id, payload(clip), clipsRef.current.map(payload)))
      onJob(j)
      const n = j.clips[nextDraft(j.clips.findIndex(c => c.id === clip.id), j.clips)]
      setNote(n ? 'Clip validé : il se crée pendant que vous passez au suivant.' : 'Clip validé : il se crée. C’était le dernier à valider.')
      if (n) setTimeout(() => go(clipsRef.current.findIndex(c => c.id === n.id)), 350)
    } catch (e) { setErr(errorText(e)) } finally { setBusy('') }
  }
  const drafts = clips.filter(c => c.status === 'draft')
  const validateAll = async () => {
    if (!drafts.length || !await confirmDialog({ message: `Valider et créer les ${drafts.length} clip${drafts.length > 1 ? 's' : ''} restant${drafts.length > 1 ? 's' : ''} tels quels ?`, confirmLabel: 'Tout créer', cancelLabel: 'Annuler' })) return
    setBusy('all'); setErr('')
    try { onJob(await run(() => api.finalize(job.id, clipsRef.current.map(payload)))) } catch (e) { setErr(errorText(e)) } finally { setBusy('') }
  }
  const reopen = async () => {
    setBusy('reopen')
    try { onJob(await run(() => api.reopenReview(job.id))); setShowRender(false) } catch (e) { setErr(errorText(e)) } finally { setBusy('') }
  }
  // Élément repéré (visage, personne, objet qui bouge) → calque suivi, montré seulement quand il est là.
  const pickCandidate = async (c: Candidate) => {
    if (!clip) return
    const comp: Composition = clip.composition || { template: 'custom', background: { type: 'blur', color: '#000000' }, layers: [] }
    const base = newLayer(c.box, ratio, comp.layers.length + 1)
    const l = { ...base, name: c.label, shape: c.kind === 'face' ? 'circle' as const : 'round' as const, border: c.kind === 'face' }
    setComposition({ ...comp, layers: [...comp.layers, l] }); setLayerSel(l.id); setCandidates(null)
    setNote(`${c.label} ajouté : suivi en cours…`)
    try {
      const r = await run(() => api.trackZone(job.id, { t: c.t, box: c.box, start: clip.start, end: clip.end }))
      if (!r.points.length) { setNote(`${c.label} ajouté (zone fixe : le suivi n’a rien trouvé).`); return }
      const [patch, msg] = trackPatch(l, r, c.t, c.box, clip)
      edit(cs => cs.map(x => x.id === clip.id && x.composition ? { ...x, composition: { ...x.composition, layers: x.composition.layers.map(y => y.id === l.id ? { ...y, ...patch } : y) } } : x))
      setNote(msg)
    } catch (e) { setErr(errorText(e)) }
  }
  const askAi = async (instructions: string) => {
    if (!clip) return
    setErr(''); setNote('')
    await flush()
    const r = await run(() => api.clipMontage(job.id, clip.id, instructions))
    setComposition(r.composition); setLayerSel(r.composition.layers[0]?.id || null); setTab('montage'); setShowRender(false)
    const reason = r.composition.reason || 'Montage proposé.'
    const usd = costUsd(r.cost)
    setNote(usd == null ? reason : `${reason} · ${fmtUsd(usd)}`)
  }

  const done = clips.filter(c => c.status === 'done').length
  const making = clips.filter(c => LOCKED.has(c.status)).length
  if (!clip) {
    return (
      <section className="card col pc-studio-empty" style={{ gap: 10 }}>
        <b>Aucun clip dans ce projet.</b>
        {!readOnly && <button type="button" className="btn btn-primary" onClick={add}><Icon name="plus" />Ajouter un moment</button>}
      </section>
    )
  }
  const st = clipState(clip)
  const v = clip.rendered_at
  const line = publicationLine(clip.publication)
  const pubPill = publicationShown(clip) && clip.publication ? publicationPill(clip.publication) : null
  // Relecture, textes, miniature et programmation arrivent après le rendu : lus sur le clip du serveur, jamais sur le brouillon.
  const srv = job.clips.find(c => c.id === clip.id)

  return (
    <section className="pc-studio" aria-label="Studio des clips">
      {/* ---- bande des clips */}
      <header className="pc-st-head">
        <div className="pc-st-nav">
          <button type="button" className="btn btn-sm btn-ghost icon-btn" onClick={() => go(idx - 1)} aria-label="Clip précédent"><Icon name="left" /></button>
          <span className="pc-st-count"><b>Clip {idx + 1}</b><span className="muted"> / {clips.length}</span></span>
          <button type="button" className="btn btn-sm btn-ghost icon-btn" onClick={() => go(idx + 1)} aria-label="Clip suivant"><Icon name="right" /></button>
          <span className="pc-st-progress tiny muted">{done} créé{done > 1 ? 's' : ''}{making ? ` · ${making} en création` : ''}{drafts.length ? ` · ${drafts.length} à valider` : ''}</span>
          {done > 0 && (
            <button type="button" className="btn btn-sm pc-st-series" onClick={() => setSeriesOpen(true)}>
              <Icon name="calendar" size={15} /><span className="pc-st-ai-long">Programmer </span>{done > 1 ? `les ${done}` : 'le clip'}
            </button>
          )}
          <span className="pc-st-save tiny muted">{readOnly ? '' : saved === 'saving' ? 'Enregistrement…' : saved === 'dirty' ? 'Modifié' : saved === 'error' ? 'Non enregistré' : 'Enregistré'}</span>
        </div>
        <ol className="pc-st-strip" aria-label="Clips du projet">
          {clips.map((c, i) => {
            const { label: l, tone } = clipState(c)
            return (
              <li key={c.id}>
                <button type="button" className={`pc-st-chip${c.id === clip.id ? ' on' : ''}`} onClick={() => go(i)} aria-current={c.id === clip.id}>
                  <span className={`pc-st-dot ${tone}`} title={l} />
                  <span className="pc-st-chip-n">#{i + 1}</span>
                  <span className="pc-st-chip-t">{c.title || 'Moment'}</span>
                  <span className="pc-st-chip-m tiny muted">{Math.round(finalDuration(c))} s{c.score != null ? ` · ${c.score}` : ''}{c.publication && PUBLICATION_MARK[c.publication.state] ? ` · ${PUBLICATION_MARK[c.publication.state]}` : ''}</span>
                </button>
              </li>
            )
          })}
          {!readOnly && <li><button type="button" className="pc-st-chip pc-st-add" onClick={add}><Icon name="plus" size={15} />Moment à {fmtTime(t)}</button></li>}
        </ol>
      </header>

      {err && <Msg kind="err">{err}</Msg>}
      {note && <Msg kind="ok">{note}</Msg>}

      <div className="pc-st-body">
        {/* ---- aperçu, notes, actions */}
        <div className="pc-st-stage">
          <div className="pc-st-title">
            <Pill tone={st.tone} dot>{st.label}</Pill>
            {pubPill && <Pill tone={pubPill.tone} dot>{fill(pubPill.text, pubPill.vars)}</Pill>}
            <span className="strong pc-clamp2">{clip.title || 'Moment'}</span>
          </div>
          <div className="pc-st-screen" onPointerDown={onSwipeStart} onPointerUp={onSwipeEnd} onPointerCancel={() => { swipe.current = null }}>
            {rendered
              ? <video key={`${clip.id}-${v}`} className="pc-vertical" src={api.fileUrl(job.id, clip.id, 'clip.mp4', v)} poster={api.fileUrl(job.id, clip.id, 'poster.jpg', v)} controls playsInline preload="metadata" />
              : <>
                  <canvas ref={canvas} width={360} height={640} aria-label="Aperçu 9:16" />
                  {inClip && clip.hook && t - clip.start < HOOK_SECONDS && <span className="pc-ed-hook" style={{ top: `${hookTop * 100}%` }}>{clip.hook}</span>}
                  {cap && (
                    <span className={`pc-ed-cap pc-style-${clip.style || 'karaoke'}`} style={{ bottom: `${(1 - subBottom) * 100}%`, left: `${defaults.sub_side * 100}%`, right: `${defaults.sub_side * 100}%` }}>
                      {cap.text.map((w, i) => <span key={i} className={i === cap.active ? 'on' : ''}>{clip.style === 'sobre' ? w : w.toUpperCase()} </span>)}
                    </span>
                  )}
                  {composing && clip.composition && layerSel && editable && (
                    <BoxEditor tone="dst" selected={layerSel} onSelect={setLayerSel}
                               boxes={clip.composition.layers.filter(l => l.id === layerSel).map(l => ({ id: l.id, box: l.dst, label: 'Place', shape: l.shape }))}
                               onChange={(id, box) => { const comp = clip.composition; if (comp) setComposition({ ...comp, layers: comp.layers.map(l => l.id === id ? { ...l, dst: box, src: l.track ? l.src : fitSrc(l.src, box, ratio) } : l) }) }} />
                  )}
                  {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
                    <span key={`${p}${i}`} className={`pc-safe pc-safe-${p}`} style={{ left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` }} />
                  )))}
                  {LOCKED.has(clip.status) && <span className="pc-st-making"><span className="pc-spin" aria-hidden="true" />{clip.status === 'running' ? 'Création du clip…' : 'Validé : en file'}</span>}
                </>}
          </div>
          {!rendered && (
            <div className="pc-st-transport">
              <button type="button" className="btn btn-sm btn-primary icon-btn" onClick={togglePlay} aria-label={playing ? 'Pause' : 'Lire le moment'}><Icon name={playing ? 'close' : 'video'} size={16} /></button>
              <input type="range" className="pc-st-scrub" min={clip.start} max={clip.end} step={0.05} value={Math.min(Math.max(t, clip.start), clip.end)}
                     onChange={e => seek(Number(e.target.value))} aria-label="Position dans le moment" />
              <span className="tiny muted pc-st-time">{fmtTime(Math.max(0, t - clip.start), true)} / {fmtTime(clip.end - clip.start, true)}</span>
            </div>
          )}
          {clip.status === 'done' && (
            <div className="pc-st-toggle">
              <Seg label="Vue" value={rendered ? 'rendu' : 'apercu'} options={[['rendu', 'Clip créé'], ['apercu', 'Aperçu']]} onChange={x => setShowRender(x === 'rendu')} />
            </div>
          )}
          <ScoreStrip clip={clip} onOpen={() => setTab('analyse')} />
          <div className="pc-st-bar">
            {clip.status === 'done' ? (
              <>
                <a className="btn btn-primary" href={api.fileUrl(job.id, clip.id, 'clip.mp4', v, true)}><Icon name="download" size={16} />MP4</a>
                <ScheduleButton job={job} clip={clip} disabled={false} />
                <a className="btn btn-sm icon-btn" href={api.fileUrl(job.id, clip.id, 'hyperframes.zip', v)} title="Projet HyperFrames (HTML + GSAP)" aria-label="Projet HyperFrames"><Icon name="layers" size={16} /></a>
                {readOnly
                  ? <button type="button" className="btn btn-sm" disabled={!!busy} onClick={reopen}><Icon name="edit" size={16} />Modifier</button>
                  : <button type="button" className="btn btn-sm btn-ghost icon-btn btn-danger" onClick={remove} aria-label="Supprimer le clip"><Icon name="trash" size={16} /></button>}
              </>
            ) : locked ? (
              <span className="small muted pc-st-wait"><span className="pc-spin pc-spin-sm" aria-hidden="true" />Création en cours : passez au clip suivant, il sera prêt ici.</span>
            ) : !readOnly ? (
              <>
                <button type="button" className="btn btn-ghost icon-btn btn-danger" onClick={remove} aria-label="Supprimer le clip"><Icon name="trash" size={16} /></button>
                <button type="button" className="btn pc-st-ai" onClick={() => setAiOpen(true)}><Icon name="star" size={16} /><span className="pc-st-ai-long">Monter avec </span>l’IA</button>
                <button type="button" className="btn btn-primary pc-st-go" disabled={!!busy} onClick={validate}>
                  <Icon name="check" size={16} />{busy === 'validate' ? 'Validation…' : clip.status === 'error' ? 'Réessayer' : 'Valider ce clip'}
                </button>
              </>
            ) : null}
          </div>
          {clip.status === 'error' && clip.error && <span className="tiny field-err">{clip.error}</span>}
          {line && (
            <a className={`pc-st-sched small ${line.tone}`} href="/planning"><Icon name="calendar" size={15} />{fill(line.text, { ...line.vars, date: line.at ? fmtWhen(line.at) : '' })}</a>
          )}
          {srv && <AiClipStatus jobId={job.id} clip={srv} />}
          {!readOnly && drafts.length > 1 && (
            <button type="button" className="linkbtn tiny pc-st-all" disabled={!!busy} onClick={validateAll}>{busy === 'all' ? 'Envoi…' : `Tout valider tel quel (${drafts.length} clips)`}</button>
          )}
        </div>

        {/* ---- réglages du clip */}
        <div className="pc-st-panel">
          <div className="pc-st-tabs">
            <Seg<Tab> label="Réglages du clip" value={tab} onChange={setTab}
                      options={[['montage', 'Montage'], ['moment', 'Moment'], ['texte', 'Texte'], ['analyse', 'Analyse']]} />
          </div>
          {locked && <Msg kind="info">Clip validé : il se crée. Il redevient modifiable une fois créé.</Msg>}
          {readOnly && <Msg kind="info">Projet terminé : « Modifier » rouvre le studio pour retoucher un clip.</Msg>}

          {/* La source reste montée (l'aperçu la dessine) ; visible dans l'onglet Montage. */}
          <div className={`pc-st-src${tab === 'montage' ? '' : ' pc-hidden'}`}>
            <div className="pc-ed-frame" ref={frame} onPointerDown={e => onFramePointer(e, 'down')} onPointerMove={e => onFramePointer(e, 'move')}>
              <video ref={video} src={api.proxyUrl(job.id)} playsInline preload="auto" muted={false} />
              {!composing && clip.layout !== 'blur' && ratio >= 0.75 && (
                <span className={`pc-ed-crop${clip.layout === 'fixed' ? ' drag' : ''}`}
                      style={{ left: `${cropBox(clip, ratio).x * 100}%`, width: `${frac * 100}%` }} />
              )}
              {clip.layout === 'track' && clip.target && (
                <span className="pc-ed-target" style={{ left: `${clip.target.x * 100}%`, top: `${clip.target.y * 100}%` }} title={`Cible à ${fmtTime(clip.target.t)}`} />
              )}
              {editable && clip.layout === 'track' && !clip.target && <span className="pc-ed-hint">Touchez la personne ou l’objet à suivre</span>}
              {editable && clip.layout === 'fixed' && <span className="pc-ed-hint">Faites glisser le cadre</span>}
              {composing && clip.composition && editable && (
                <BoxEditor tone="src" selected={layerSel} onSelect={setLayerSel}
                           boxes={clip.composition.layers.map(l => ({ id: l.id, box: srcAt(l, t), label: l.name, shape: l.shape, aspect: srcAspect(l.dst, ratio) }))}
                           onChange={(id, box) => { const comp = clip.composition; if (comp) setComposition({ ...comp, layers: comp.layers.map(l => {
                             if (l.id !== id) return l
                             if (!l.track) return { ...l, src: box }
                             const cur = srcAt(l, t)
                             const dx = box.x + box.w / 2 - (cur.x + cur.w / 2), dy = box.y + box.h / 2 - (cur.y + cur.h / 2)
                             return { ...l, src: { ...box }, track: { ...l.track, points: l.track.points.map(p => [p[0], p[1] + dx, p[2] + dy, ...p.slice(3)] as typeof p) } }
                           }) }) }}
                           onLasso={drawing === 'lasso' ? pts => {
                             const comp = clip.composition
                             if (!comp) return
                             const l = lassoLayer(pts, ratio, comp.layers.length + 1)
                             setDrawing(false)
                             if (!l) { setErr('Détourage trop petit : entourez l’élément d’un trait continu.'); return }
                             setComposition({ ...comp, layers: [...comp.layers, l] }); setLayerSel(l.id)
                           } : undefined}
                           extra={candidates?.map((c, i) => (
                             <button key={`cand${i}`} type="button" className={`pc-cand-box pc-cand-${c.kind}`} title={c.label}
                                     style={{ left: `${c.box.x * 100}%`, top: `${c.box.y * 100}%`, width: `${c.box.w * 100}%`, height: `${c.box.h * 100}%` }}
                                     onPointerDown={e => e.stopPropagation()} onClick={() => pickCandidate(c)}>
                               <b>{c.label}</b>
                             </button>
                           ))}
                           onDraw={drawing === 'rect' ? box => {
                             const comp = clip.composition
                             if (!comp) return
                             const l = newLayer(box, ratio, comp.layers.length + 1)
                             setComposition({ ...comp, layers: [...comp.layers, l] }); setLayerSel(l.id); setDrawing(false)
                           } : undefined} />
              )}
              {composing && drawing && <span className="pc-ed-hint">{drawing === 'lasso' ? 'Entourez l’élément d’un trait continu' : 'Tracez la zone à prendre'}</span>}
            </div>
            <span className="tiny muted">Vidéo d’origine : {composing ? 'réglez ici la zone prise par chaque calque, et sa place sur l’aperçu.' : 'le cadre montre ce qui sera gardé.'}</span>
          </div>

          {tab === 'montage' && (
            <div className="col" style={{ gap: 14 }}>
              <div className="field">Cadrage 9:16
                <Seg<Layout> label="Cadrage" value={editLayout(clip.layout)}
                             options={EDIT_LAYOUTS} onChange={layout => editable && update(clip.id, { layout, ...(layout === 'fixed' && clip.crop_x == null ? { crop_x: 0.5 } : {}) })} />
                <span className="field-hint">{clip.layout === 'track' ? 'Touchez la cible sur l’image : elle est suivie sur tout le moment.'
                  : clip.layout === 'fixed' ? 'Faites glisser le cadre sur l’image.' : clip.layout === 'blur' ? 'Vidéo entière sur un fond flou.'
                  : clip.layout === 'compose' ? 'Zones de la vidéo empilées : modèles, IA, zones tracées, suivi, effets.'
                  : clip.layout === 'speaker' ? 'Le cadre montre la personne qui parle, et parfois l’autre, au rendu.' : 'Le cadre suit le visage, au rendu.'}</span>
              </div>
              {composing
                ? <ComposePanel jobId={job.id} clip={clip} ratio={ratio} t={t} templates={templates} layerSel={layerSel} onLayerSel={setLayerSel}
                                onChange={setComposition} flush={flush} drawing={drawing} onDrawing={setDrawing} onAi={() => setAiOpen(true)} readOnly={!editable}
                                candidates={candidates} onCandidates={setCandidates} onPick={pickCandidate} />
                : editable && (
                  <button type="button" className="pc-ai-card pc-ai-cta" onClick={() => setAiOpen(true)}>
                    <span className="pc-ai-ico" aria-hidden="true"><Icon name="star" size={16} /></span>
                    <span className="col" style={{ gap: 2, flex: 1, textAlign: 'left' }}>
                      <b className="small">Monter ce clip avec l’IA</b>
                      <span className="tiny muted">Calques (tête, jeu, élément suivi), effets : prêt à valider. Consigne possible.</span>
                    </span>
                    <Icon name="right" size={16} />
                  </button>
                )}
            </div>
          )}

          {tab === 'moment' && (
            <div className="col" style={{ gap: 12 }}>
              <div className="row" style={{ gap: 8 }}>
                <span className="small">{fmtTime(clip.start, true)} → {fmtTime(clip.end, true)} · <b>{finalDuration(clip).toFixed(1)} s</b></span>
                <DurationHint seconds={finalDuration(clip)} />
              </div>
              <Timeline duration={duration} clips={clips} sel={clip.id} t={t} heatmap={job.source.heatmap || []} words={words}
                        onSelect={id => go(clips.findIndex(c => c.id === id))} onSeek={seek} onBounds={(id, s, e) => editable && setBounds(id, s, e)} />
              <Detail clip={clip} words={words} t={t} onBounds={(id, s, e) => editable && setBounds(id, s, e)} onSeek={seek} />
              {clip.reason && <p className="small muted">{clip.reason}</p>}
              <DerushPanel jobId={job.id} clip={clip} editable={editable} t={t} onChange={p => update(clip.id, p)} onSeek={seek} />
            </div>
          )}

          {tab === 'texte' && <PlatformTexts texts={srv?.texts} />}
          {tab === 'texte' && (
            <fieldset className="col pc-st-fields" style={{ gap: 14 }} disabled={!editable}>
              <label className="field">Accroche <span className="field-hint">À l’écran les 3 premières secondes. Courte : 8 mots au plus.</span>
                <input className="input" maxLength={90} value={clip.hook} onChange={e => update(clip.id, { hook: e.target.value })} />
              </label>
              <label className="field">Titre
                <input className="input" maxLength={120} value={clip.title} onChange={e => update(clip.id, { title: e.target.value })} />
              </label>
              <label className="field">Légende
                <textarea className="textarea" rows={3} maxLength={2200} value={clip.caption} onChange={e => update(clip.id, { caption: e.target.value })} />
              </label>
              <label className="field">Hashtags <span className={`field-hint${clip.hashtags.length > HASHTAGS_TIKTOK ? ' field-err' : ''}`}>{clip.hashtags.length > HASHTAGS_TIKTOK ? 'TikTok en garde 5 au plus.' : '5 au plus pour TikTok.'}</span>
                <input className="input" value={clip.hashtags.join(' ')} placeholder="#astuce #cuisine"
                       onChange={e => update(clip.id, { hashtags: parseHashtags(e.target.value) })} />
              </label>
              <div className="field">Sous-titres
                <Seg<Style> label="Style des sous-titres" value={(clip.style || 'karaoke') as Style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => update(clip.id, { style })} />
              </div>
              <label className="field">Hauteur des sous-titres <span className="field-hint">{Math.round(subBottom * 100)} % depuis le haut</span>
                <input type="range" min={0.4} max={0.95} step={0.01} value={subBottom} onChange={e => update(clip.id, { sub_bottom: Number(e.target.value) })} />
              </label>
              <div className="col" style={{ gap: 6 }}>
                <span className="pc-label">Zones des applis sur l’aperçu</span>
                <div className="row" style={{ gap: 6 }}>
                  {(Object.keys(SAFE_ZONES) as Platform9x16[]).map(p => (
                    <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                            onClick={() => setSafe(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])}>{SAFE_ZONES[p].label}</button>
                  ))}
                </div>
                {hits.length > 0 && <Pill tone="warn" dot>Sous-titres sous l’interface {hits.map(p => SAFE_ZONES[p].label).join(', ')}</Pill>}
              </div>
              <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }}
                      onClick={() => edit(cs => sameSubStyleForAll(cs, clip))}>
                Même style et hauteur de sous-titres pour tous
              </button>
            </fieldset>
          )}

          {tab === 'analyse' && srv && <AiSettingsList clip={srv} />}
          {tab === 'analyse' && <Analysis clip={clip} />}
        </div>
      </div>

      {seriesOpen && <ScheduleSheet job={job} clips={clips} onClose={() => setSeriesOpen(false)} onJob={onJob} />}
      {aiOpen && <AiSheet clip={clip} onClose={() => setAiOpen(false)} onRun={async i => { await askAi(i); setAiOpen(false) }} />}
    </section>
  )
}

function DurationHint({ seconds }: { seconds: number }) {
  const { label, tone } = durationHint(seconds)
  return <Pill tone={tone}>{label}</Pill>
}

/** Bandeau des notes sous l'aperçu : moment, montage, meilleur réseau et vues estimées. */
function ScoreStrip({ clip, onOpen }: { clip: Clip; onOpen: () => void }) {
  const mont = montageScore(clip)
  const best = bestPlatform(clip.kpis)
  const views = best && clip.kpis?.views?.[best.id]
  return (
    <button type="button" className="pc-st-scores" onClick={onOpen} aria-label="Voir l’analyse du clip">
      <Score label="Moment" value={clip.score} />
      <Score label="Montage" value={mont} />
      <span className="pc-st-kpi"><span className="tiny muted">Réseau</span><b>{best ? PLATFORM[best.id] : '—'}</b></span>
      <span className="pc-st-kpi"><span className="tiny muted">Vues estimées</span><b>{views ? `~${fmtCount(views.mid)}` : '—'}</b></span>
    </button>
  )
}

function Score({ label, value }: { label: string; value: number | null | undefined }) {
  const tone = scoreToneStrict(value)
  return (
    <span className="pc-st-kpi">
      <span className="tiny muted">{label}</span>
      <b className={`pc-score-${tone}`}>{value == null ? '—' : value}</b>
    </span>
  )
}

/** Onglet Analyse : notes détaillées du moment et du montage, réseaux, vues estimées, conseils. */
function Analysis({ clip }: { clip: Clip }) {
  const sc = clip.scores || {}
  const subs = SUB.filter(([k]) => typeof sc[k] === 'number')
  const k = clip.kpis
  const m = clip.montage_kpi
  const uniq = adviceOf(clip)
  return (
    <div className="col" style={{ gap: 16 }}>
      <AnalysisBlock title="Moment" score={clip.score} hint={sc.estimated ? 'Estimé sans IA (pics d’audience, débit, questions).' : undefined}>
        {subs.length > 0
          ? <div className="pc-bars">{subs.map(([key, label, help]) => <Bar key={key} label={label} help={help} value={sc[key] as number} />)}</div>
          : <span className="tiny muted">Notes détaillées : disponibles sur les nouveaux projets.</span>}
        {(sc.why || clip.reason) && <p className="small">{sc.why || clip.reason}</p>}
      </AnalysisBlock>
      <AnalysisBlock title="Montage" score={montageScore(clip)}>
        {m?.details
          ? <ul className="pc-checks">{montageChecks(m).map(([key, c]) => (
              <li key={key} className={`pc-check ${c.ok ? 'ok' : 'ko'}`}>
                <span className="pc-check-ico" aria-hidden="true">{c.ok ? '✓' : '!'}</span>
                <span className="small">{c.note}</span>
                <span className="tiny muted pc-check-pts">{Math.round(c.points)}/{c.max}</span>
              </li>
            ))}</ul>
          : <span className="tiny muted">Le montage est noté à la création du projet et après chaque retouche.</span>}
      </AnalysisBlock>
      {k?.platforms && k.platforms.length > 0 && (
        <section className="col" style={{ gap: 8 }}>
          <span className="pc-label">Réseaux et vues estimées</span>
          {platformsByFit(k).map(p => {
            const v = k.views?.[p.id]
            return (
              <div key={p.id} className="pc-plat">
                <span className="pc-plat-name strong small">{PLATFORM[p.id]}</span>
                <span className="pc-bar"><i style={{ width: `${p.fit}%` }} /></span>
                <span className="small pc-plat-v">{v ? `${fmtCount(v.low)} – ${fmtCount(v.high)}` : '—'}</span>
                {(p.why || k.duration_ok?.[p.id]) && <span className="tiny muted pc-plat-why">{[p.why, k.duration_ok?.[p.id]?.note].filter(Boolean).join(' · ')}</span>}
              </div>
            )
          })}
          {k.basis && <span className="tiny muted">{k.basis}</span>}
          {k.confidence && <span className="row-nw" style={{ gap: 6 }}><span className="tiny muted">Fiabilité de l’estimation</span><Pill tone={k.confidence === 'bonne' ? 'ok' : k.confidence === 'moyenne' ? 'warn' : 'muted'}>{k.confidence}</Pill></span>}
        </section>
      )}
      {uniq.length > 0 && (
        <section className="col" style={{ gap: 6 }}>
          <span className="pc-label">Conseils</span>
          <ul className="pc-advice">{uniq.map((a, i) => <li key={i} className="small">{a}</li>)}</ul>
        </section>
      )}
    </div>
  )
}

function AnalysisBlock({ title, score, hint, children }: { title: string; score: number | null | undefined; hint?: string; children: ReactNode }) {
  const tone = scoreToneStrict(score)
  return (
    <section className="pc-an card col" style={{ gap: 8 }}>
      <div className="row-nw" style={{ justifyContent: 'space-between' }}>
        <span className="strong">{title}</span>
        <span className={`pc-an-score pc-score-${tone}`}>{score == null ? '—' : score}<small>/100</small></span>
      </div>
      {hint && <span className="tiny muted">{hint}</span>}
      {children}
    </section>
  )
}

function Bar({ label, help, value }: { label: string; help: string; value: number }) {
  const tone = scoreToneStrict(value)
  return (
    <div className="pc-barrow" title={help}>
      <span className="small">{label}</span>
      <span className={`pc-bar ${tone}`}><i style={{ width: `${Math.max(2, Math.min(100, value))}%` }} /></span>
      <b className="small">{value}</b>
    </div>
  )
}

/** Montage par l'IA d'un clip, avec une consigne facultative. */
function AiSheet({ clip, onClose, onRun }: { clip: Clip; onClose: () => void; onRun: (instructions: string) => Promise<void> }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try { await onRun(text) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const ideas = useMemo(() => IDEAS, [])
  return (
    <Sheet title="Monter ce clip avec l’IA" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 12 }}>
        <span className="small muted">Claude regarde 5 images de « {clip.title || 'ce moment'} », repère visages et éléments, et place les calques. Le montage actuel est remplacé ; vous pourrez tout retoucher.</span>
        <label className="field">Consigne (facultatif)
          <textarea className="textarea" rows={3} maxLength={800} value={text} placeholder="Ex. : mets la moto en incrustation quand elle passe" onChange={e => setText(e.target.value)} />
        </label>
        <div className="pc-ideas">
          {ideas.map(i => <button key={i} type="button" className="pc-idea small" onClick={() => setText(i)}>{i}</button>)}
        </div>
        {err && <Msg kind="err">{err}</Msg>}
        <button type="button" className="btn btn-primary btn-block btn-lg" disabled={busy} onClick={go}>
          <Icon name="star" />{busy ? 'Claude regarde le moment…' : 'Monter le clip'}
        </button>
      </div>
    </Sheet>
  )
}
