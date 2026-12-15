import { useEffect, useRef, useState } from 'react'
import { getSubmissionNotes, getSubmissions, patchSubmission, type Submission, type SubmissionStatus } from './api'
import { GrooveGrid } from '../components/Groove'
import { playGrid } from '../drumSynth'
import { Chips, errText, ListState, useAdmin, usePaged } from './shared'

export default function Submissions() {
  const { t, run, day } = useAdmin()
  const [status, setStatus] = useState<'all' | SubmissionStatus>('pending')
  const [sort, setSort] = useState<'new' | 'votes'>('new')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState('')
  const [playing, setPlaying] = useState<number | null>(null)
  const stopRef = useRef<(() => void) | null>(null)
  const list = usePaged(offset => getSubmissions({ status: status === 'all' ? undefined : status, sort, offset })
    .then(d => { setCounts(d.counts); return d }), `${status}|${sort}`)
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
        <Chips value={sort} onChange={setSort} options={[['new', t.subSortNew], ['votes', t.subSortVotes]]} />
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
                <span>{s.bpm} BPM · {s.beats_per_bar}/4 · {t.subBars(s.bars)} · {t.subNotes(s.notes.length)} · {t.subVotes(s.votes)}</span>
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
              <GrooveGrid g={s} label={t.subPattern(s.title)} />
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
