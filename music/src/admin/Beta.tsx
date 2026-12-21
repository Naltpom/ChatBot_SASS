import { useEffect, useState } from 'react'
import { getBeta, getBetaMove, type BetaMail, type BetaMove, type BetaPlatform, type BetaSignup, type BetaStatus } from './api'
import { Chips, Debounced, ListState, useAdmin, usePaged } from './shared'

const REMIND_DAYS = 7
const hour = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

function Mail({ m }: { m: BetaMail }) {
  const { t, day } = useAdmin()
  return (
    <details>
      <summary>{t.betaMail[m.kind]} {t.betaOn(day(m.at), hour(m.at))}</summary>
      <p className="muted">{t.betaTo} {m.to}</p>
      <p><b>{m.subject}</b></p>
      <p style={{ whiteSpace: 'pre-wrap' }}>{m.text}</p>
    </details>
  )
}

function MailState({ b }: { b: BetaSignup }) {
  const { t, day } = useAdmin()
  const remindOn = b.notified_at && !b.reminded_at && !b.connected
    ? new Date(new Date(b.notified_at).getTime() + REMIND_DAYS * 86400000).toISOString() : null
  return (
    <div className="adm-facts" style={{ flexDirection: 'column', alignItems: 'flex-start' }}>
      {b.mails.map(m => <Mail key={m.kind} m={m} />)}
      {b.email_failed_at && <span className="msg err">{t.betaFailed(day(b.email_failed_at), hour(b.email_failed_at))}</span>}
      {!b.notified_at && !b.email_failed_at && <span className="muted">{b.connected ? t.betaNoMail : t.betaWaiting}</span>}
      {remindOn && <span className="muted">{t.betaRemindOn(day(remindOn))}</span>}
    </div>
  )
}

export default function Beta() {
  const { t, run, day } = useAdmin()
  const [platform, setPlatform] = useState<'all' | BetaPlatform>('all')
  const [status, setStatus] = useState<'all' | BetaStatus>('all')
  const [q, setQ] = useState('')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [move, setMove] = useState<BetaMove | null>(null)
  const list = usePaged(offset => getBeta({ platform: platform === 'all' ? undefined : platform,
    status: status === 'all' ? undefined : status, q: q || undefined, offset }).then(d => { setCounts(d.counts); return d }), `${platform}|${status}|${q}`)
  const n = (k: string) => counts[k] || 0
  useEffect(() => { run(getBetaMove).then(setMove, () => setMove(null)) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <p className="muted">{t.betaHint}</p>
      {!!move?.count && <p className="msg ok" role="status">{t.betaMove(move.count)}</p>}
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.betaSearch} />
        <Chips value={platform} onChange={setPlatform} options={[['all', `${t.all} ${n('all')}`], ['android', `Android ${n('android')}`], ['ios', `iOS ${n('ios')}`]]} />
        <Chips value={status} onChange={setStatus} options={[['all', t.all], ['pending', `${t.betaPending} ${n('pending')}`], ['invited', `${t.betaInvited} ${n('invited')}`]]} />
      </div>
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
              </div>
              <MailState b={b} />
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
