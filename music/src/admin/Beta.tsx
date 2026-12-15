import { useState } from 'react'
import { getBeta, getPlayEmails, patchBeta, type BetaPlatform, type BetaSignup, type BetaStatus } from './api'
import { Chips, Debounced, errText, ListState, useAdmin, usePaged } from './shared'

export default function Beta() {
  const { t, run, day } = useAdmin()
  const [platform, setPlatform] = useState<'all' | BetaPlatform>('all')
  const [status, setStatus] = useState<'all' | BetaStatus>('all')
  const [q, setQ] = useState('')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const list = usePaged(offset => getBeta({ platform: platform === 'all' ? undefined : platform,
    status: status === 'all' ? undefined : status, q: q || undefined, offset }).then(d => { setCounts(d.counts); return d }), `${platform}|${status}|${q}`)
  const n = (k: string) => counts[k] || 0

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
    try { await run(() => patchBeta(b.id, next)) }
    catch (e) { list.update(x => x.id === b.id, { status: b.status }); setMsg({ ok: false, text: errText(e, t) }) }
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
              </div>
              <div className="adm-facts">
                {b.play_email && <span>{t.playEmail} <b>{b.play_email}</b></span>}
                <span className="muted">{day(b.created_at)} · {b.lang.toUpperCase()}</span>
              </div>
              <div className="adm-actions">
                <button type="button" className="btn ghost small" onClick={() => toggle(b)}>{b.status === 'invited' ? t.betaUninvite : t.betaInvite}</button>
              </div>
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
