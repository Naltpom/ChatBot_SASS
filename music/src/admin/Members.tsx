// Les comptes de music.chapote.fr (adhésion « music ») ; le propriétaire de la plateforme est admin partout, sans
// action possible sur sa ligne.
import { useEffect, useState } from 'react'
import { useAuth } from '../auth'
import { ApiError } from '../api'
import { Modal } from '../components/ui'
import { getMembers, putMember, type AdminMember } from './api'
import { Chips, Debounced, errText, eur, Retry, useAdmin } from './shared'

type Change = { status?: 'active' | 'blocked'; role?: 'member' | 'admin'; pro_gift?: boolean }

function Avatar({ m }: { m: AdminMember }) {
  const [ok, setOk] = useState(true)
  return m.avatar_url && ok
    ? <img className="adm-avatar" src={m.avatar_url} alt="" loading="lazy" onError={() => setOk(false)} />
    : <span className="adm-avatar" aria-hidden="true">{(m.name || m.nickname || m.email || '?').slice(0, 1).toUpperCase()}</span>
}

export default function Members() {
  const { t, run, day } = useAdmin()
  const { me } = useAuth()
  const [q, setQ] = useState('')
  const [role, setRole] = useState<'all' | 'admin'>('all')
  const [data, setData] = useState<{ total: number; items: AdminMember[] } | null>(null)
  const [err, setErr] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState<number | null>(null)
  const [rowMsg, setRowMsg] = useState<{ id: number; text: string } | null>(null)
  const [confirm, setConfirm] = useState<AdminMember | null>(null)

  useEffect(() => {
    let alive = true
    setErr('')
    run(() => getMembers({ q: q || undefined, role: role === 'admin' ? 'admin' : undefined }))
      .then(d => { if (alive) setData(d) }, e => { if (alive) setErr(errText(e, t)) })
    return () => { alive = false }
  }, [q, role, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  const apply = async (m: AdminMember, body: Change) => {
    setBusy(m.id); setRowMsg(null)
    try {
      const r = await run(() => putMember(m.id, body))
      setData(d => d && { ...d, items: d.items.map(x => (x.id === r.id ? r : x)) })
    } catch (e) {
      if ((e as ApiError).status !== 403) setRowMsg({ id: m.id, text: errText(e, t) })
    } finally { setBusy(null) }
  }

  const items = data?.items || []
  return (
    <>
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.memberSearch} />
        <Chips value={role} onChange={setRole} options={[['all', t.all], ['admin', t.admins]]} />
      </div>
      <p className="muted">{t.proGiftHint}</p>
      {err && <Retry text={err} onRetry={() => setReload(n => n + 1)} />}
      {!data ? (!err && <p className="empty">{t.loading}</p>) : (
        <>
          <p className="adm-count">{t.members(data.total)}{data.total > items.length ? ` · ${t.newest(items.length)}` : ''}</p>
          {items.length === 0 ? <p className="empty">{t.noMember}</p> : (
            <ul className="adm-list">
              {items.map(m => {
                const self = m.id === me?.id
                return (
                  <li key={m.id} className={`adm-row${m.status === 'blocked' ? ' blocked' : ''}`}>
                    <div className="adm-who">
                      <Avatar m={m} />
                      <div>
                        <b>{m.name || m.email}</b>
                        {m.nickname && <small> @{m.nickname.replace(/^@/, '')}</small>}
                        <small>{m.email}</small>
                      </div>
                    </div>
                    <div className="adm-tags">
                      {m.owner ? <span className="adm-tag owner">{t.owner}</span>
                        : <span className={`adm-tag${m.role === 'admin' ? ' admin' : ''}`}>{m.role === 'admin' ? t.roleAdmin : t.roleMember}</span>}
                      <span className={`adm-tag${m.status === 'blocked' ? ' danger' : ' ok'}`}>{m.status === 'blocked' ? t.blocked : t.active}</span>
                      {self && <span className="adm-tag">{t.you}</span>}
                      {m.pro_gift && <span className="adm-tag admin">{t.proGift}</span>}
                    </div>
                    <div className="adm-facts">
                      <span>{t.orders(m.orders)} · {eur(m.spent_cents)}</span>
                      <span>{t.signup(m.signup_app || '—', day(m.created_at))}</span>
                      <span>{m.last_login ? t.lastLogin(day(m.last_login)) : t.never}</span>
                    </div>
                    <div className="adm-actions">
                      <label className="adm-pro">
                        <button type="button" className={`adm-switch${m.pro_gift ? ' on' : ''}`} role="switch" aria-checked={m.pro_gift}
                                aria-label={`${t.proGift} : ${m.name || m.email}`} disabled={busy === m.id}
                                onClick={() => apply(m, { pro_gift: !m.pro_gift })} />
                        <span aria-hidden="true">{t.proGift}</span>
                      </label>
                    {!m.owner && !self && (
                      <>
                        <button type="button" className="btn ghost small" disabled={busy === m.id}
                                onClick={() => apply(m, { role: m.role === 'admin' ? 'member' : 'admin' })}>{m.role === 'admin' ? t.removeAdmin : t.makeAdmin}</button>
                        {m.status === 'blocked'
                          ? <button type="button" className="btn ghost small" disabled={busy === m.id} onClick={() => apply(m, { status: 'active' })}>{t.unblock}</button>
                          : <button type="button" className="btn ghost small danger" disabled={busy === m.id} onClick={() => setConfirm(m)}>{t.block}</button>}
                      </>
                    )}
                    </div>
                    {rowMsg?.id === m.id && <div className="msg err" role="alert">{rowMsg.text}</div>}
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}
      <Modal open={!!confirm} title={t.blockTitle} onClose={() => setConfirm(null)}>
        {confirm && <p>{t.blockText(confirm.name || confirm.email)}</p>}
        <div className="actions">
          <button type="button" className="btn block danger" onClick={() => { const m = confirm; setConfirm(null); if (m) apply(m, { status: 'blocked' }) }}>{t.block}</button>
          <button type="button" className="btn ghost block" onClick={() => setConfirm(null)}>{t.cancel}</button>
        </div>
      </Modal>
    </>
  )
}
