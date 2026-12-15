import { useEffect, useRef, useState } from 'react'
import { getSubmissionNotes, getSubmissions, patchSubmission, type Submission, type SubmissionStatus } from './api'
import { playGrid } from './drumSynth'
import { Chips, errText, ListState, useAdmin, usePaged } from './shared'

// Ordre d'affichage des pistes (haut en bas), comme l'éditeur de l'app ; les valeurs sont les numéros de piste.
const ROWS = [2, 7, 1, 4, 5, 3, 6, 8, 0]

function Pattern({ s, label }: { s: Submission; label: string }) {
  const steps = s.bars * s.beats_per_bar * s.steps_per_beat
  const perBar = s.beats_per_bar * s.steps_per_beat
  const pitched = s.instrument !== 'batterie'
  const lanes = pitched ? s.notes.map(n => n[1]) : []
  const top = pitched ? Math.max(...lanes, 60) : 0
  const rows = pitched ? top - Math.min(...lanes, 60) + 1 : ROWS.length
  const y = (lane: number) => (pitched ? top - lane : ROWS.indexOf(lane))
  return (
    <div className="adm-pattern">
      <svg viewBox={`0 0 ${steps * 4} ${rows * 4}`} width={Math.max(steps * 4, 160)} height={Math.min(rows, 24) * 4 * 2.5}
        preserveAspectRatio="none" role="img" aria-label={label}>
        {Array.from({ length: s.bars }, (_, b) => (
          <rect key={b} x={b * perBar * 4} y={0} width={0.4} height={rows * 4} className="bar" />
        ))}
        {s.notes.map(([step, lane, vel]) => (
          <rect key={`${step}-${lane}`} x={step * 4 + 0.5} y={y(lane) * 4 + 0.5} width={3} height={3} rx={0.8}
            className={pitched ? (lane < 60 ? 'foot' : 'hand') : lane === 8 || lane === 0 ? 'foot' : 'hand'} opacity={0.35 + (vel / 127) * 0.65} />
        ))}
      </svg>
    </div>
  )
}

export default function Submissions() {
  const { t, run, day } = useAdmin()
  const [status, setStatus] = useState<'all' | SubmissionStatus>('pending')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState('')
  const [playing, setPlaying] = useState<number | null>(null)
  const stopRef = useRef<(() => void) | null>(null)
  const list = usePaged(offset => getSubmissions({ status: status === 'all' ? undefined : status, offset })
    .then(d => { setCounts(d.counts); return d }), status)
  const n = (k: string) => counts[k] || 0

  useEffect(() => () => stopRef.current?.(), [])

  const listen = (s: Submission) => {
    stopRef.current?.()
    stopRef.current = null
    if (playing === s.id) { setPlaying(null); return }
    setPlaying(s.id)
    stopRef.current = playGrid(s, () => { setPlaying(p => (p === s.id ? null : p)); stopRef.current = null })
  }

  const download = async (s: Submission) => {
    setMsg('')
    try {
      const data = await run(() => getSubmissionNotes(s.id))
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: 'application/json' }))
      a.download = `ghosthands-submission-${s.id}.json`
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    } catch (e) { setMsg(errText(e, t)) }
  }

  const decide = async (s: Submission, next: SubmissionStatus) => {
    setMsg('')
    list.update(x => x.id === s.id, { status: next })
    try { await run(() => patchSubmission(s.id, next)) }
    catch (e) { list.update(x => x.id === s.id, { status: s.status }); setMsg(errText(e, t)) }
  }

  return (
    <>
      <p className="muted">{t.subHint}</p>
      <div className="adm-tools">
        <Chips value={status} onChange={setStatus} options={[['pending', `${t.subPending} ${n('pending')}`],
          ['selected', `${t.subSelected} ${n('selected')}`], ['declined', `${t.subDeclined} ${n('declined')}`], ['all', `${t.all} ${n('all')}`]]} />
      </div>
      {msg && <div className="msg err" role="alert">{msg}</div>}
      <ListState list={list} empty={t.noSubmissions}>{items => (
        <ul className="adm-list">
          {items.map(s => (
            <li key={s.id} className="adm-row adm-sub-row">
              <div>
                <b>{s.title}</b>
                <small className="adm-sub muted">{t.subBy(s.credit_name)} · {s.email}</small>
              </div>
              <div className="adm-tags">
                <span className={`adm-tag${s.status === 'selected' ? ' ok' : s.status === 'declined' ? ' danger' : ''}`}>
                  {s.status === 'selected' ? t.subSelected : s.status === 'declined' ? t.subDeclined : t.subPending}
                </span>
              </div>
              <div className="adm-facts">
                <span>{s.bpm} BPM · {s.beats_per_bar}/4 · {t.subBars(s.bars)} · {t.subNotes(s.notes.length)}</span>
                <span className="muted">{t.subConsent(day(s.consent_at), s.consent_terms)}</span>
              </div>
              <div className="adm-actions">
                <button type="button" className="btn ghost small" aria-pressed={playing === s.id} onClick={() => listen(s)}>
                  {playing === s.id ? t.subStop : t.subListen}
                </button>
                <button type="button" className="btn ghost small" onClick={() => download(s)}>{t.subDownload}</button>
                {s.status !== 'selected' && <button type="button" className="btn small" onClick={() => decide(s, 'selected')}>{t.subSelect}</button>}
                {s.status === 'pending' && <button type="button" className="btn ghost small" onClick={() => decide(s, 'declined')}>{t.subDecline}</button>}
                {s.status !== 'pending' && <button type="button" className="btn ghost small" onClick={() => decide(s, 'pending')}>{t.subReset}</button>}
              </div>
              <Pattern s={s} label={t.subPattern(s.title)} />
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
