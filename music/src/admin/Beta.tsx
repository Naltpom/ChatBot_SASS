import { useEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../api'
import { Modal } from '../components/ui'
import { getBeta, getBetaEmail, getPlayEmails, patchBeta, sendBetaEmail, type BetaEmail, type BetaPlatform, type BetaSignup, type BetaStatus } from './api'
import { Chips, Debounced, errText, ListState, useAdmin, usePaged } from './shared'
import type { AdminText } from './text'

const REMIND_DAYS = 7
const mailErr = (e: unknown, t: AdminText) => t.betaBlocked[(e as ApiError)?.code] || errText(e, t)

function MailDialog({ signup, onClose, onSent }: { signup: BetaSignup | null; onClose: () => void; onSent: (at: string) => void }) {
  const { t, run } = useAdmin()
  const [mail, setMail] = useState<BetaEmail | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    if (!signup) return
    let alive = true
    setMail(null); setErr('')
    run(() => getBetaEmail(signup.id)).then(m => { if (alive) setMail(m) }).catch(e => { if (alive) setErr(mailErr(e, t)) })
    return () => { alive = false }
  }, [signup?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!signup || !mail) return
    setBusy(true); setErr('')
    try { onSent((await run(() => sendBetaEmail(signup.id, { subject: mail.subject, text: mail.text }))).notified_at) }
    catch (e) { setErr(mailErr(e, t)) }
    finally { setBusy(false) }
  }
  return (
    <Modal open={!!signup} title={t.betaMailTitle} onClose={onClose}>
      {!mail && !err && <p>{t.loading}</p>}
      {mail && (
        <form className="auth-form" onSubmit={submit}>
          <p>{t.betaTo} <b>{mail.to}</b></p>
          <label><span className="field-label">{t.betaSubject}</span>
            <input className="field" required maxLength={200} value={mail.subject} onChange={e => setMail({ ...mail, subject: e.target.value })} /></label>
          <label><span className="field-label">{t.betaBody}</span>
            <textarea className="field" required maxLength={5000} rows={12} value={mail.text} onChange={e => setMail({ ...mail, text: e.target.value })} /></label>
          <button className="btn block" type="submit" disabled={busy || !mail.subject.trim() || !mail.text.trim()}>{busy ? '…' : t.betaSend}</button>
        </form>
      )}
      {err && <div className="msg err" role="status">{err}</div>}
    </Modal>
  )
}

export default function Beta() {
  const { t, run, day } = useAdmin()
  const [platform, setPlatform] = useState<'all' | BetaPlatform>('all')
  const [status, setStatus] = useState<'all' | BetaStatus>('all')
  const [q, setQ] = useState('')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const list = usePaged(offset => getBeta({ platform: platform === 'all' ? undefined : platform,
    status: status === 'all' ? undefined : status, q: q || undefined, offset }).then(d => { setCounts(d.counts); return d }), `${platform}|${status}|${q}`)
  const [mailFor, setMailFor] = useState<BetaSignup | null>(null)
  const n = (k: string) => counts[k] || 0
  const later = (iso: string) => new Date(new Date(iso).getTime() + REMIND_DAYS * 86400000).toISOString()

  const copy = async () => {
    setMsg(null)
    try {
      const emails = await run(getPlayEmails)
      await navigator.clipboard.writeText(emails.join(', '))
      setMsg({ ok: true, text: t.copied(emails.length) })
    } catch (e) { setMsg({ ok: false, text: errText(e, t) }) }
  }
  const toggle = async (b: BetaSignup) => {
    const next: BetaStatus = b.status === 'invited' ? 'pending' : 'invited'
    list.update(x => x.id === b.id, { status: next })
    try { const r = await run(() => patchBeta(b.id, next)); list.update(x => x.id === b.id, r) }
    catch (e) { list.update(x => x.id === b.id, { status: b.status }); setMsg({ ok: false, text: errText(e, t) }) }
  }
  const sent = (at: string) => {
    if (mailFor) list.update(x => x.id === mailFor.id, { notified_at: at, can_notify: false })
    setMailFor(null); setMsg({ ok: true, text: t.betaMailSent })
  }

  return (
    <>
      <p className="muted">{t.betaHint}</p>
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.betaSearch} />
        <Chips value={platform} onChange={setPlatform} options={[['all', `${t.all} ${n('all')}`], ['android', `Android ${n('android')}`], ['ios', `iOS ${n('ios')}`]]} />
        <Chips value={status} onChange={setStatus} options={[['all', t.all], ['pending', `${t.betaPending} ${n('pending')}`], ['invited', `${t.betaInvited} ${n('invited')}`]]} />
        <div><button type="button" className="btn ghost small" onClick={copy}>{t.copyPlay}</button></div>
      </div>
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
      <ListState list={list} empty={t.noBeta}>{items => (
        <ul className="adm-list">
          {items.map(b => (
            <li key={b.id} className="adm-row adm-order">
              <div><b>{b.name || b.email}</b><small className="adm-sub muted">{b.email}</small></div>
              <div className="adm-tags">
                <span className="adm-tag">{b.platform === 'ios' ? 'iOS' : 'Android'}</span>
                <span className={`adm-tag${b.status === 'invited' ? ' ok' : ''}`}>{b.status === 'invited' ? t.betaInvited : t.betaPending}</span>
                {b.connected && <span className="adm-tag ok">{t.betaConnected}</span>}
              </div>
              <div className="adm-facts">
                {b.play_email && <span>{t.playEmail} <b>{b.play_email}</b></span>}
                <span className="muted">{day(b.created_at)} · {b.lang.toUpperCase()}</span>
                {b.notified_at && <span>{t.betaSentOn(day(b.notified_at))}{!b.connected && <span className="muted">
                  {' · '}{b.reminded_at ? t.betaRemindedOn(day(b.reminded_at)) : t.betaRemindOn(day(later(b.notified_at)))}</span>}</span>}
              </div>
              <div className="adm-actions">
                <button type="button" className="btn ghost small" onClick={() => toggle(b)}>{b.status === 'invited' ? t.betaUninvite : t.betaInvite}</button>
                {b.can_notify && <button type="button" className="btn small" onClick={() => setMailFor(b)}>{t.betaNotify}</button>}
              </div>
            </li>
          ))}
        </ul>
      )}</ListState>
      <MailDialog signup={mailFor} onClose={() => setMailFor(null)} onSent={sent} />
    </>
  )
}
