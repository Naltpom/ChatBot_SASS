// Clip Maker : pièces de la page d'un projet (coût de l'IA, programmation d'un clip, relecture et textes de l'IA) et
// rafraîchissement des listes.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { giveToComposer } from '../../../lib/handoff'
import { Icon } from '../../../ui/ui'
import { Pill } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { clipFilePath, fmtUsd, postText, type Clip, type ClipTexts, type CostSummary } from '../../../core/apps/clip/jobs/clip.ts'
import { aiSettingRows, autoScheduleLine, clipFileName, costRows, hasCover, platformTexts, postRef, reviewBadge, reviewProblems } from '../../../core/apps/clip/jobs/clip-jobs.ts'

const fill = (text: string, vars: Record<string, string | number>) => text.replaceAll(/\{(\w+)\}/g, (m, k) => k in vars ? String(vars[k]) : m)
const fmtWhen = (iso: string) => new Date(iso).toLocaleString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** Rappelle `fn` toutes les `ms` tant que `active` (et l'onglet visible). */
export function usePoll(fn: () => void, active: boolean, ms = 2000) {
  const f = useRef(fn)
  useLayoutEffect(() => { f.current = fn })
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => { if (document.visibilityState === 'visible') f.current() }, ms)
    return () => clearInterval(id)
  }, [active, ms])
}

/** Coût de Claude pour un projet (ou au total) : montant, et détail par modèle et par outil, une ligne chacun, le détail
 *  sous le nom pour tenir sur un téléphone. */
export function CostCard({ costs, tools, title = 'Coût IA de ce projet' }: { costs?: CostSummary | null; tools?: Record<string, string>; title?: string }) {
  if (!costs || !costs.calls) return null
  const calls = (n: number) => (n > 1 ? t('{n} appels', { n }) : t('1 appel'))
  return (
    <div className="card col pc-cost" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className="strong small">{t(title)}</span>
        <span className="pc-cost-total">{fmtUsd(costs.usd)}</span>
      </div>
      <ul className="pc-cost-rows">
        {costRows(costs, tools).map(r => (
          <li key={`${r.kind}${r.key}`} className={`pc-cost-row${r.kind === 'tool' ? ' muted' : ''}`}>
            <span className="pc-cost-name">
              <span className="small">{r.kind === 'tool' ? t(r.label) : r.label}</span>
              <span className="tiny muted">{r.kind === 'model'
                ? `${calls(r.calls)} · ${t('{in} k + {out} k jetons', { in: Math.round((r.input ?? 0) / 1000), out: Math.round((r.output ?? 0) / 1000) })}`
                : calls(r.calls)}</span>
            </span>
            {r.kind === 'model' ? <b className="small">{fmtUsd(r.usd)}</b> : <span className="small">{fmtUsd(r.usd)}</span>}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** Ouvre le clip créé dans « Nouvelle publication » (comptes et heure choisis là-bas). */
export function ScheduleButton({ job, clip, disabled }: { job: { id: string }; clip: Clip; disabled: boolean }) {
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const r = await fetch(clipFilePath(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
      if (!r.ok) throw new Error(`Clip indisponible (${r.status})`)
      const name = `${clipFileName(clip.title)}.mp4`
      const file = new File([await r.blob()], name, { type: 'video/mp4' })
      giveToComposer({ file, preview: URL.createObjectURL(file), title: clip.title || 'Clip',
                       caption: postText(clip.caption || '', clip.hashtags || []), ref: postRef(job.id, clip.id) })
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

/** Relecture par l'IA, miniature et programmation automatique d'un clip (carte du projet et studio). */
export function AiClipStatus({ jobId, clip }: { jobId: string; clip: Clip }) {
  const badge = reviewBadge(clip.ai_review)
  const problems = reviewProblems(clip.ai_review)
  const line = autoScheduleLine(clip.auto_schedule)
  const cover = hasCover(clip) ? clip.cover : null
  if (!badge && !line && !cover) return null
  return (
    <div className="pc-ai-status">
      {cover && (
        <a className="pc-cover" href={clipFilePath(jobId, clip.id, 'cover.jpg', clip.rendered_at)} target="_blank" rel="noreferrer" title="Miniature choisie par l’IA">
          <img src={clipFilePath(jobId, clip.id, 'cover.jpg', clip.rendered_at)} alt={`Miniature : ${cover.text}`} width={54} height={96} loading="lazy" />
        </a>
      )}
      <div className="col" style={{ gap: 4, minWidth: 0 }}>
        {badge && <span className="row"><Pill tone={badge.tone} dot>{badge.label}</Pill></span>}
        {problems.length > 0 && (
          <ul className="pc-review">{problems.map((x, i) => <li key={i} className="tiny"><b>{x.label}</b>{x.detail ? ` : ${x.detail}` : ''}</li>)}</ul>
        )}
        {line && <span className={`tiny ${line.tone === 'danger' ? 'status-danger' : line.tone === 'warn' ? 'status-warn' : 'muted'}`}>{fill(line.text, { ...line.vars, date: line.at ? fmtWhen(line.at) : '' })}</span>}
      </div>
    </div>
  )
}

/** Réglages choisis par l'IA pour un clip, avec leur raison. */
export function AiSettingsList({ clip }: { clip: Clip }) {
  const rows = aiSettingRows(clip.ai_settings)
  if (!rows.length) return null
  return (
    <section className="pc-an card col" style={{ gap: 8 }} aria-label="Réglages choisis par l’IA">
      <span className="strong">Réglages choisis par l’IA</span>
      <ul className="pc-ai-rows">
        {rows.map(r => <li key={r.key}><span className="small"><b>{r.label}</b> : {fill(r.value.text, r.value.vars)}</span>{r.reason && <span className="tiny muted">{r.reason}</span>}</li>)}
      </ul>
    </section>
  )
}

/** Textes de chaque plateforme écrits par l'IA (programmation automatique). */
export function PlatformTexts({ texts }: { texts?: ClipTexts }) {
  const list = platformTexts(texts)
  if (!list.length) return null
  return (
    <section className="col" style={{ gap: 8 }} aria-label="Textes par plateforme">
      <span className="pc-label">Textes par plateforme (IA)</span>
      {list.map(x => (
        <div key={x.platform} className="pc-texts card col" style={{ gap: 4 }}>
          <b className="small">{x.label}</b>
          {x.fields.map(f => <span key={f.label} className="small"><span className="muted">{f.label} : </span>{f.value}</span>)}
        </div>
      ))}
    </section>
  )
}
