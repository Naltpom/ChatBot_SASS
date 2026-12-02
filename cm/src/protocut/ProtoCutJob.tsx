// Proto Cut : page d'un projet (/admin/proto-cut/:id). Avancement étape par étape (rafraîchi toutes les 2 s),
// fiche et courbe d'audience de la vidéo, résumé de Claude, clips (lecture, téléchargement MP4, projet HyperFrames,
// légende à copier, retouche des bornes / accroche / style / cadrage puis nouveau rendu), clip choisi à la main dans
// la transcription, nouvelle sélection avec une autre consigne.
import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { giveToComposer } from '../composer/handoff'
import { confirmDialog } from '../components/confirm'
import { Icon, Msg, Seg, Sheet, Skeleton } from '../components/ui'
import { BackTo, Pill, Progress, errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Clip, Job, Layout, Options, Segment, Style } from './api'
import { LAYOUT_LABEL, STEPS, STYLE_LABEL, busy, fmtSize, fmtTime, postText, scoreTone } from './logic'
import { CostCard, Heatmap, OptionsForm, SourceCard, StylePreview, usePoll } from './parts'
import { STATUS_PILL } from './ProtoCut'
import Editor from './Editor'
import './protocut.css'

export default function ProtoCutJob() {
  const { id = '' } = useParams()
  const run = useAdmin()
  const nav = useNavigate()
  const [job, setJob] = useState<Job | null>(null)
  const [err, setErr] = useState('')
  const [actionErr, setActionErr] = useState('')
  const [sheet, setSheet] = useState<null | 'analyze' | 'manual' | { edit: Clip }>(null)
  const [place, setPlace] = useState({ sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13 })
  useEffect(() => { run(api.getSettings).then(s => setPlace({ sub_bottom: s.sub_bottom, sub_side: s.sub_side, hook_top: s.hook_top })).catch(() => {}) }, [run])
  const load = useCallback(() => run(() => api.getJob(id)).then(j => { setJob(j); setErr('') }).catch(e => setErr(errorText(e))), [run, id])
  useEffect(() => { load() }, [load])
  usePoll(load, !!job && (busy(job.status) || job.clips.some(c => c.status === 'running')), 2000)

  const act = async (fn: () => Promise<Job>) => {
    setActionErr('')
    try { setJob(await run(fn)); setSheet(null); return true } catch (e) { setActionErr(errorText(e)); return false }
  }
  const remove = async () => {
    if (!await confirmDialog({ message: 'Supprimer ce projet, sa vidéo et ses clips ?', confirmLabel: 'Supprimer', cancelLabel: 'Garder', danger: true })) return
    try { await run(() => api.deleteJob(id)); nav('/admin/proto-cut?onglet=projets') } catch (e) { setActionErr(errorText(e)) }
  }

  if (err && !job) return <div className="pc col"><BackTo to="/admin/proto-cut?onglet=projets" label="Proto Cut" /><Msg kind="err">{err}</Msg></div>
  if (!job) return <div className="pc col"><Skeleton h={120} /><Skeleton h={300} /></div>
  const [label, tone] = STATUS_PILL[job.status] || [job.status, 'muted']
  const working = busy(job.status)
  const canEdit = !working && job.steps.transcribe.status === 'done'
  return (
    <div className="pc col" style={{ gap: 16 }}>
      <BackTo to="/admin/proto-cut?onglet=projets" label="Proto Cut" />
      <SourceCard source={job.source} thumb={job.has_thumb ? api.thumbUrl(job.id) : null}>
        <span className="row" style={{ gap: 8 }}>
          <Pill tone={tone} dot>{label}</Pill>
          {job.source.url && <a className="small" href={job.source.url} target="_blank" rel="noreferrer">Voir l'originale <Icon name="external" size={13} /></a>}
        </span>
      </SourceCard>

      {(working || job.status === 'error' || job.status === 'interrupted') && <StepsCard job={job} onRetry={() => act(() => api.retryJob(id))} />}
      {actionErr && <Msg kind="err">{actionErr}</Msg>}

      <Heatmap source={job.source} clips={job.clips} onPick={c => document.getElementById(`clip-${c.id}`)?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' })} />

      {job.analysis && (
        <div className="card col" style={{ gap: 6 }}>
          <span className="row-nw" style={{ gap: 8 }}>
            <Icon name="star" size={16} />
            <span className="strong">{job.analysis.by === 'claude' ? 'Sélection de Claude' : 'Sélection automatique (sans IA)'}</span>
          </span>
          {job.analysis.summary && <p className="small">{job.analysis.summary}</p>}
          {job.usage && <span className="tiny muted">{job.usage.model} · {job.usage.input_tokens.toLocaleString('fr-FR')} jetons lus{job.usage.cache_read ? ` (${job.usage.cache_read.toLocaleString('fr-FR')} en cache)` : ''}, {job.usage.output_tokens.toLocaleString('fr-FR')} écrits</span>}
          {job.options.instructions && <span className="tiny muted">Consigne : « {job.options.instructions} »</span>}
          {job.analysis.auto && <span className="tiny muted">Nombre de clips automatique : {job.analysis.max_clips} au plus pour cette durée, {job.clips.length} retenu{job.clips.length > 1 ? 's' : ''}.</span>}
        </div>
      )}

      <CostCard costs={job.costs} />

      {job.status === 'review' && <Editor key={job.id + (job.updated_at || '')} job={job} onJob={setJob} defaults={place} />}

      {job.status !== 'review' && job.clips.length > 0 && (
        <section className="col" style={{ gap: 10 }} aria-labelledby="pc-clips">
          <div className="row" style={{ justifyContent: 'space-between' }}>
            <h2 id="pc-clips" className="pc-h2">{job.clips.length} clip{job.clips.length > 1 ? 's' : ''}</h2>
          </div>
          <ul className="pc-clips">
            {job.clips.map((c, i) => <ClipCard key={c.id} job={job} clip={c} rank={i + 1} locked={working}
                                               onEdit={() => setSheet({ edit: c })}
                                               onDelete={async () => { if (await confirmDialog({ message: `Supprimer le clip « ${c.title} » ?`, confirmLabel: 'Supprimer', cancelLabel: 'Garder', danger: true })) act(() => api.deleteClip(id, c.id)) }} />)}
          </ul>
        </section>
      )}

      <div className="pc-actions">
        {job.status === 'done' && job.clips.length > 0 && (
          <button type="button" className="btn btn-primary" onClick={() => act(() => api.reopenReview(id))}><Icon name="edit" />Ajuster les moments</button>
        )}
        <button type="button" className="btn" disabled={!canEdit} onClick={() => setSheet('analyze')}><Icon name="refresh" />Nouvelle sélection</button>
        {job.status !== 'review' && <button type="button" className="btn" disabled={!canEdit} onClick={() => setSheet('manual')}><Icon name="plus" />Clip à la main</button>}
        <button type="button" className="btn btn-ghost btn-danger" disabled={working} onClick={remove}><Icon name="trash" />Supprimer le projet</button>
      </div>

      {sheet === 'analyze' && <AnalyzeSheet job={job} onClose={() => setSheet(null)} onRun={o => act(() => api.reanalyze(id, o))} />}
      {sheet === 'manual' && <ManualSheet job={job} onClose={() => setSheet(null)} onRun={c => act(() => api.addClip(id, c))} />}
      {sheet && typeof sheet === 'object' && <EditSheet job={job} clip={sheet.edit} onClose={() => setSheet(null)} onRun={c => act(() => api.editClip(id, sheet.edit.id, c))} />}
    </div>
  )
}

function StepsCard({ job, onRetry }: { job: Job; onRetry: () => void }) {
  const failed = job.status === 'error' || job.status === 'interrupted'
  return (
    <section className="card col pc-steps" aria-label="Avancement" aria-live="polite">
      <ol>
        {STEPS.map(([k, label]) => {
          const st = job.steps[k]
          return (
            <li key={k} className={`pc-step pc-step-${st.status}`}>
              <span className="pc-step-dot" aria-hidden="true">{st.status === 'done' ? <Icon name="check" size={14} /> : st.status === 'error' ? '!' : ''}</span>
              <span className="col" style={{ gap: 4, minWidth: 0, flex: 1 }}>
                <span className="row-nw" style={{ justifyContent: 'space-between' }}>
                  <span className="strong small">{label}</span>
                  {st.status === 'running' && <span className="tiny muted">{Math.round(st.progress * 100)} %</span>}
                </span>
                {st.status === 'running' && <Progress value={Math.round(st.progress * 100)} max={100} label={label} />}
                {st.detail && st.status !== 'todo' && <span className="tiny muted pc-clamp2">{st.detail}</span>}
              </span>
            </li>
          )
        })}
      </ol>
      {failed && <Msg kind="err">{job.error || job.message}</Msg>}
      {failed && <button type="button" className="btn btn-primary" onClick={onRetry}><Icon name="refresh" />Relancer là où ça s'est arrêté</button>}
      {!failed && job.message && <span className="small muted">{job.message}</span>}
    </section>
  )
}

function ClipCard({ job, clip, rank, locked, onEdit, onDelete }: { job: Job; clip: Clip; rank: number; locked: boolean; onEdit: () => void; onDelete: () => void }) {
  const [copied, setCopied] = useState(false)
  const done = clip.status === 'done'
  const v = clip.rendered_at
  const copy = async () => {
    try { await navigator.clipboard.writeText(postText(clip.caption, clip.hashtags)); setCopied(true); setTimeout(() => setCopied(false), 1500) } catch { /* refusé */ }
  }
  return (
    <li className="pc-clip card" id={`clip-${clip.id}`}>
      <div className="pc-clip-video">
        {done
          ? <video src={api.fileUrl(job.id, clip.id, 'clip.mp4', v)} poster={api.fileUrl(job.id, clip.id, 'poster.jpg', v)} controls playsInline preload="none" />
          : <span className="pc-clip-wait">
              {clip.status === 'error' ? <><Icon name="info" size={22} /><span className="small">{clip.error || 'Rendu raté'}</span></>
                : <><span className="pc-spin" aria-hidden="true" /><span className="small">{clip.status === 'running' ? 'Rendu…' : 'En attente'}</span></>}
            </span>}
        <span className="pc-rank">#{rank}</span>
      </div>
      <div className="col" style={{ gap: 8 }}>
        <div className="row-nw" style={{ justifyContent: 'space-between', alignItems: 'flex-start' }}>
          <span className="strong pc-clamp2">{clip.title}</span>
          {clip.score != null && <Pill tone={scoreTone(clip.score)}>{clip.score}/100</Pill>}
        </div>
        <span className="tiny muted">{fmtTime(clip.start)} → {fmtTime(clip.end)} · {Math.round(clip.end - clip.start)} s · {STYLE_LABEL[clip.style || 'karaoke']} · {LAYOUT_LABEL[clip.layout || 'auto']}{clip.size ? ` · ${fmtSize(clip.size)}` : ''}</span>
        {clip.hook && <span className="small">« {clip.hook} »</span>}
        {clip.reason && <span className="small muted">{clip.reason}</span>}
        {(clip.caption || clip.hashtags.length > 0) && (
          <button type="button" className="pc-caption" onClick={copy} aria-label="Copier la légende et les hashtags">
            <span className="small">{clip.caption}</span>
            {clip.hashtags.length > 0 && <span className="small pc-tags">{clip.hashtags.join(' ')}</span>}
            <span className="tiny muted row-nw" style={{ gap: 4 }}><Icon name={copied ? 'check' : 'text'} size={13} />{copied ? 'Copié' : 'Copier'}</span>
          </button>
        )}
        <div className="pc-clip-actions">
          <a className={`btn btn-sm btn-primary${done ? '' : ' pc-off'}`} href={done ? api.fileUrl(job.id, clip.id, 'clip.mp4', v) + `${v ? '&' : '?'}dl=1` : undefined} aria-disabled={!done}>
            <Icon name="download" size={16} />MP4
          </a>
          <a className={`btn btn-sm${done ? '' : ' pc-off'}`} href={done ? api.fileUrl(job.id, clip.id, 'hyperframes.zip', v) : undefined} aria-disabled={!done}
             title="Projet HyperFrames (HTML + GSAP) à retoucher puis re-rendre avec npx hyperframes render">
            <Icon name="layers" size={16} />HyperFrames
          </a>
          <ScheduleButton job={job} clip={clip} disabled={!done} />
          <button type="button" className="btn btn-sm" disabled={locked} onClick={onEdit}><Icon name="edit" size={16} />Retoucher</button>
          <button type="button" className="btn btn-sm btn-ghost icon-btn" disabled={locked} onClick={onDelete} aria-label="Supprimer le clip"><Icon name="trash" size={16} /></button>
        </div>
      </div>
    </li>
  )
}

function Stepper({ label, value, onChange, min, max }: { label: string; value: number; onChange: (v: number) => void; min: number; max: number }) {
  const set = (v: number) => onChange(Math.round(Math.min(max, Math.max(min, v)) * 10) / 10)
  return (
    <div className="field">{label}
      <div className="pc-stepper">
        <button type="button" className="btn btn-sm" onClick={() => set(value - 2)} aria-label={`${label} : 2 s plus tôt`}>−2</button>
        <button type="button" className="btn btn-sm" onClick={() => set(value - 0.5)} aria-label={`${label} : 0,5 s plus tôt`}>−½</button>
        <span className="pc-stepper-val">{fmtTime(value, true)}</span>
        <button type="button" className="btn btn-sm" onClick={() => set(value + 0.5)} aria-label={`${label} : 0,5 s plus tard`}>+½</button>
        <button type="button" className="btn btn-sm" onClick={() => set(value + 2)} aria-label={`${label} : 2 s plus tard`}>+2</button>
      </div>
    </div>
  )
}

function EditSheet({ job, clip, onClose, onRun }: { job: Job; clip: Clip; onClose: () => void; onRun: (c: Partial<Clip>) => Promise<boolean> }) {
  const dur = job.source.duration || job.media?.duration || clip.end + 60
  const [c, setC] = useState({ start: clip.start, end: clip.end, title: clip.title, hook: clip.hook, caption: clip.caption,
                               style: (clip.style || 'karaoke') as Style, layout: (clip.layout || 'auto') as Layout })
  const [sending, setSending] = useState(false)
  const set = (p: Partial<typeof c>) => setC(prev => ({ ...prev, ...p }))
  const len = c.end - c.start
  return (
    <Sheet title="Retoucher le clip" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 14 }}>
        <Stepper label="Début" value={c.start} min={0} max={c.end - 3} onChange={start => set({ start })} />
        <Stepper label="Fin" value={c.end} min={c.start + 3} max={dur} onChange={end => set({ end })} />
        <span className={`tiny ${len > 180 || len < 3 ? 'field-err' : 'muted'}`}>Durée : {len.toFixed(1)} s</span>
        <label className="field">Accroche (3 premières secondes)
          <input className="input" maxLength={90} value={c.hook} onChange={e => set({ hook: e.target.value })} />
        </label>
        <label className="field">Titre
          <input className="input" maxLength={120} value={c.title} onChange={e => set({ title: e.target.value })} />
        </label>
        <label className="field">Légende
          <textarea className="textarea" rows={3} maxLength={2200} value={c.caption} onChange={e => set({ caption: e.target.value })} />
        </label>
        <div className="field">Sous-titres
          <Seg<Style> label="Style des sous-titres" value={c.style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => set({ style })} />
          <StylePreview style={c.style} />
        </div>
        <div className="field">Cadrage
          <Seg<Layout> label="Cadrage" value={c.layout} options={(['auto', 'left', 'center', 'right', 'blur'] as Layout[]).map(l => [l, LAYOUT_LABEL[l]])} onChange={layout => set({ layout })} />
        </div>
        <div className="pc-sheet-actions">
          <button type="button" className="btn btn-primary btn-block btn-lg" disabled={sending || len < 3 || len > 180}
                  onClick={async () => { setSending(true); if (!await onRun(c)) setSending(false) }}>
            {sending ? 'Envoi…' : 'Enregistrer'}
          </button>
          <span className="tiny muted">Bornes, accroche, style ou cadrage changés : le clip est rendu à nouveau (quelques dizaines de secondes).</span>
        </div>
      </div>
    </Sheet>
  )
}

function AnalyzeSheet({ job, onClose, onRun }: { job: Job; onClose: () => void; onRun: (o: Partial<Options>) => Promise<boolean> }) {
  const [o, setO] = useState<Options>({ ...job.options, instructions: '' })
  const [sending, setSending] = useState(false)
  return (
    <Sheet title="Nouvelle sélection" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 14 }}>
        <p className="small muted">Les clips actuels sont remplacés. La transcription est gardée : seule la sélection et le rendu recommencent.</p>
        <OptionsForm value={o} onChange={setO} duration={job.source.duration || job.media?.duration} source={job.source.kind === 'url' ? job.source : null} jobId={job.id} />
        <div className="pc-sheet-actions">
          <button type="button" className="btn btn-primary btn-block btn-lg" disabled={sending}
                  onClick={async () => { setSending(true); if (!await onRun(o)) setSending(false) }}><Icon name="bolt" />{sending ? 'Envoi…' : 'Relancer la sélection'}</button>
        </div>
      </div>
    </Sheet>
  )
}

function ManualSheet({ job, onClose, onRun }: { job: Job; onClose: () => void; onRun: (c: Partial<Clip>) => Promise<boolean> }) {
  const run = useAdmin()
  const [segs, setSegs] = useState<Segment[] | null>(null)
  const [err, setErr] = useState('')
  const [a, setA] = useState<number | null>(null)
  const [b, setB] = useState<number | null>(null)
  const [title, setTitle] = useState('')
  const [sending, setSending] = useState(false)
  useEffect(() => { run(() => api.getTranscript(job.id)).then(t => setSegs(t.segments)).catch(e => setErr(errorText(e))) }, [run, job.id])
  const pick = (i: number) => {
    if (a == null || b != null) { setA(i); setB(null) }
    else if (i < a) { setB(a); setA(i) }
    else setB(i)
  }
  const lo = a == null ? null : a, hi = b ?? a
  const start = lo != null && segs ? segs[lo].s : null
  const end = hi != null && segs ? segs[hi].e : null
  const len = start != null && end != null ? end - start : 0
  return (
    <Sheet title="Clip à la main" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 12 }}>
        <p className="small muted">Touchez la première phrase, puis la dernière.</p>
        {err && <Msg kind="err">{err}</Msg>}
        {!segs && !err && <Skeleton h={240} />}
        {segs && (
          <ol className="pc-transcript">
            {segs.map((s, i) => {
              const on = lo != null && hi != null && i >= lo && i <= hi
              const inClip = job.clips.some(c => s.s >= c.start - 0.2 && s.e <= c.end + 0.3)
              return (
                <li key={i}>
                  <button type="button" className={`pc-seg${on ? ' on' : ''}${inClip ? ' in-clip' : ''}`} onClick={() => pick(i)} aria-pressed={on}>
                    <span className="tiny muted pc-seg-t">{fmtTime(s.s)}</span><span className="small">{s.t}</span>
                  </button>
                </li>
              )
            })}
          </ol>
        )}
        <label className="field">Titre (facultatif)
          <input className="input" maxLength={120} value={title} onChange={e => setTitle(e.target.value)} />
        </label>
        <div className="pc-sheet-actions">
          <button type="button" className="btn btn-primary btn-block btn-lg" disabled={sending || start == null || len < 3 || len > 180}
                  onClick={async () => { setSending(true); if (!await onRun({ start: Math.max(0, start! - 0.08), end: end! + 0.15, title: title || undefined })) setSending(false) }}>
            {start == null ? 'Choisissez les phrases' : `Créer le clip (${Math.round(len)} s)`}
          </button>
          {len > 180 && <span className="tiny field-err">3 minutes au plus.</span>}
        </div>
      </div>
    </Sheet>
  )
}

/** « Programmer » : le clip part dans le formulaire de publication de cm (vidéo, titre, légende + hashtags pré-remplis) ;
 *  on y choisit les comptes et l'heure comme pour toute publication. */
function ScheduleButton({ job, clip, disabled }: { job: Job; clip: Clip; disabled: boolean }) {
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const r = await fetch(api.fileUrl(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
      if (!r.ok) throw new Error(`Clip indisponible (${r.status})`)
      const name = `${(clip.title || 'clip').replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').toLowerCase() || 'clip'}.mp4`
      giveToComposer({ file: new File([await r.blob()], name, { type: 'video/mp4' }), title: clip.title || 'Clip',
                       caption: postText(clip.caption || '', clip.hashtags || []) })
      nav('/nouvelle?depuis=proto-cut')
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  return (
    <>
      <button type="button" className="btn btn-sm" disabled={disabled || busy} onClick={go} title="Ouvrir dans « Nouvelle publication » pour choisir les comptes et l’heure">
        <Icon name="calendar" size={16} />{busy ? 'Préparation…' : 'Programmer'}
      </button>
      {err && <span className="tiny field-err">{err}</span>}
    </>
  )
}
