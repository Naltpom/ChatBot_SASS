// Clip Maker → Projets : recherche, filtres de statut, et pour chaque projet son origine, sa date, l'état de son travail
// ou la raison de son erreur, ses publications et un geste direct (relancer, supprimer, valider les moments). Liste
// relue toutes les 3 s tant qu'un projet travaille.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { confirmDialog } from '../../../ui/confirm'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { errorText, useAdmin } from '../../espace/settings'
import { Pill, Progress } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import { useNow } from '../../../lib/hooks'
import { STEPS, fmtTime } from '../../../core/apps/clip/jobs/clip.ts'
import { STATUS_PILL, listPollActive, publicationParts } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import {
  JOB_ACTION_LABEL, JOB_FILTERS, JOB_ORIGIN_LABEL, filterJobs, jobActions, jobDetail, jobFilterCounts, jobOrigin, jobShowsProgress, type JobFilter,
} from '../../../core/apps/clip/jobs/clip-home.ts'
import * as api from '../api'
import type { JobSummary } from '../api'
import { CLIP_ROOT, SourceLogo, relTime } from './home-parts'
import { usePoll } from './parts'

const POLL_MS = 3000

export default function JobsTab() {
  const run = useAdmin()
  const [jobs, setJobs] = useState<JobSummary[] | null>(null)
  const [err, setErr] = useState('')
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<JobFilter>('all')
  const now = useNow(60000)
  const load = useCallback(() => run(api.listJobs).then(r => { setJobs(r.items); setErr('') }).catch(e => setErr(errorText(e))), [run])
  useEffect(() => { load() }, [load])
  usePoll(load, listPollActive(jobs), POLL_MS)
  if (err && !jobs) return <Msg kind="err">{err}</Msg>
  if (!jobs) return <div className="pc-jobs"><Skeleton h={120} n={4} /></div>
  if (!jobs.length) {
    return (
      <Empty title={t('Aucun projet pour l’instant')} icon="folder">
        <p>{t('Collez un lien, cherchez une vidéo ou importez un fichier : les clips arrivent ici.')}</p>
        <Link className="btn btn-primary" to={CLIP_ROOT}><Icon name="plus" />{t('Nouveau projet')}</Link>
      </Empty>
    )
  }
  const counts = jobFilterCounts(jobs, query)
  const shown = filterJobs(jobs, filter, query)
  return (
    <div className="col pc-jobs-tab">
      <div className="pc-jobs-tools">
        <label className="field pc-jobs-search">{t('Chercher un projet')}
          <input className="input" type="search" enterKeyHint="search" autoComplete="off" placeholder={t('Titre, chaîne, lien')}
                 value={query} onChange={e => setQuery(e.target.value)} />
        </label>
        <div className="pc-chips pc-chips-scroll" role="group" aria-label={t('Statut')}>
          {JOB_FILTERS.map(([k, label]) => (
            <button key={k} type="button" className="chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>
              {t(label)} <span className="pc-count">{counts[k]}</span>
            </button>
          ))}
        </div>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      {shown.length
        ? <ul className="pc-jobs">{shown.map(j => <JobCard key={j.id} j={j} now={now} onChanged={load} />)}</ul>
        : <Empty title={t('Aucun projet ne correspond')} icon="search">{t('Changez la recherche ou le filtre.')}</Empty>}
    </div>
  )
}

function JobCard({ j, now, onChanged }: { j: JobSummary; now: number; onChanged: () => void }) {
  const run = useAdmin()
  const [acting, setActing] = useState(false)
  const [actionErr, setActionErr] = useState('')
  const { label, tone } = STATUS_PILL[j.status] ?? { label: j.status, tone: 'muted' as const }
  const origin = jobOrigin(j)
  const detail = jobDetail(j)
  const to = `${CLIP_ROOT}/${j.id}`
  const step = j.status === 'running' ? STEPS.find(([k]) => k === j.step)?.[1] : null
  const act = async (fn: () => Promise<unknown>) => {
    setActing(true); setActionErr('')
    try { await run(fn); onChanged() } catch (e) { setActionErr(errorText(e)) } finally { setActing(false) }
  }
  const remove = async () => {
    const ok = await confirmDialog({ message: t('Supprimer ce projet, sa vidéo et ses clips ?'), confirmLabel: t('Supprimer'), cancelLabel: t('Garder'), danger: true })
    if (ok) act(() => api.deleteJob(j.id))
  }
  const meta = [relTime(j.created_at * 1000, now), t(JOB_ORIGIN_LABEL[origin]), ...(j.duration != null ? [fmtTime(j.duration)] : [])].join(' · ')
  return (
    <li className="pc-job-card">
      <Link to={to} className="pc-job-link">
        <span className="pc-thumb pc-job-thumb">
          {(j.has_thumb || j.thumbnail) ? <img src={j.has_thumb ? api.thumbUrl(j.id) : j.thumbnail ?? undefined} alt="" loading="lazy" /> : <Icon name="video" />}
          <span className={`pc-origin-badge pc-origin-${origin}`} title={t(JOB_ORIGIN_LABEL[origin])}><SourceLogo source={origin} size={14} /></span>
        </span>
        <span className="pc-job-text">
          <span className="row-nw" style={{ gap: 6 }}><Pill tone={tone} dot>{t(label)}</Pill>{step && <span className="tiny muted ellipsis">{t(step)}</span>}</span>
          <span className="strong pc-clamp2">{j.title || t('Sans titre')}</span>
          <span className="tiny muted">{meta}</span>
          {detail && <span className={`small pc-job-detail ${detail.tone === 'danger' ? 'status-danger' : 'muted'}`}>{t(detail.text, { ...detail.vars, step: t(String(detail.vars.step ?? '')) })}</span>}
          {publicationParts(j.publications).length > 0 && (
            <span className="tiny">{publicationParts(j.publications).map(p => (
              <span key={p.text} className={p.tone === 'danger' ? 'status-danger' : 'muted'}>{t(p.text, p.vars)}</span>
            )).reduce<React.ReactNode[]>((acc, el, i) => (i ? [...acc, ' · ', el] : [el]), [])}</span>
          )}
        </span>
        <Icon name="right" size={16} />
      </Link>
      {jobShowsProgress(j) && <Progress value={Math.round(j.progress * 100)} max={100} label={t('Avancement')} />}
      <JobActions j={j} to={to} acting={acting} onRetry={() => act(() => api.retryJob(j.id))} onDelete={remove} />
      {actionErr && <span className="small field-err" role="alert">{actionErr}</span>}
    </li>
  )
}

function JobActions({ j, to, acting, onRetry, onDelete }: { j: JobSummary; to: string; acting: boolean; onRetry: () => void; onDelete: () => void }) {
  const actions = jobActions(j)
  if (!actions.length) return null
  return (
    <div className="pc-job-actions">
      {actions.map(a => a === 'review'
        ? <Link key={a} className="btn btn-primary" to={to}>{t(JOB_ACTION_LABEL[a])}</Link>
        : <button key={a} type="button" className={`btn${a === 'delete' ? ' btn-ghost btn-danger' : ''}`} disabled={acting} onClick={a === 'retry' ? onRetry : onDelete}>
            <Icon name={a === 'retry' ? 'refresh' : 'trash'} size={16} />{t(JOB_ACTION_LABEL[a])}
          </button>)}
    </div>
  )
}
