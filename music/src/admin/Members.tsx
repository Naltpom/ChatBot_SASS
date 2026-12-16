// Les comptes de music.chapote.fr (adhésion « music ») : une liste à parcourir, une fiche pour agir. Le propriétaire de
// la plateforme est admin partout, sans action possible sur son rôle ni son accès.
import { useEffect, useState } from 'react'
import { useAuth } from '../auth'
import { ApiError } from '../api'
import { useI18n } from '../i18n'
import { Modal } from '../components/ui'
import { getMembers, putMember, type AdminMember } from './api'
import { ago, isOnline, type Activity } from './activity'
import { Chips, Debounced, errText, eur, Retry, useAdmin } from './shared'

type Change = { status?: 'active' | 'blocked'; role?: 'member' | 'admin'; pro_gift?: boolean }
type Filter = 'all' | 'online' | 'admin'

function Avatar({ m, online, big }: { m: AdminMember; online: boolean; big?: boolean }) {
  const [ok, setOk] = useState(true)
  return (
    <span className={`mbr-avatar${big ? ' big' : ''}`}>
      {m.avatar_url && ok
        ? <img src={m.avatar_url} alt="" loading="lazy" onError={() => setOk(false)} />
        : <span aria-hidden="true">{(m.name || m.nickname || m.email || '?').slice(0, 1).toUpperCase()}</span>}
      {online && <i className="mbr-dot" aria-hidden="true" />}
    </span>
  )
}

function Badges({ m }: { m: AdminMember }) {
  const { t } = useAdmin()
  return (
    <>
      {m.owner ? <span className="mbr-badge owner">{t.owner}</span> : m.role === 'admin' && <span className="mbr-badge admin">{t.roleAdmin}</span>}
      {m.status === 'blocked' && <span className="mbr-badge danger">{t.blocked}</span>}
      {m.pro_gift && <span className="mbr-badge pro">{t.proGift}</span>}
    </>
  )
}

export default function Members() {
  const { t, run, day } = useAdmin()
  const { lang } = useI18n()
  const { me } = useAuth()
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [data, setData] = useState<{ total: number; items: AdminMember[] } | null>(null)
  const [err, setErr] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [sheetMsg, setSheetMsg] = useState('')
  const [openId, setOpenId] = useState<number | null>(null)
  const [confirmBlock, setConfirmBlock] = useState(false)
  const [now, setNow] = useState(Date.now)

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 30_000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    let alive = true
    setErr('')
    run(() => getMembers({ q: q || undefined, role: filter === 'admin' ? 'admin' : undefined }))
      .then(d => { if (alive) { setData(d); setNow(Date.now()) } }, e => { if (alive) setErr(errText(e, t)) })
    return () => { alive = false }
  }, [q, filter === 'admin', reload]) // eslint-disable-line react-hooks/exhaustive-deps

  const apply = async (m: AdminMember, body: Change) => {
    setBusy(true); setSheetMsg('')
    try {
      const r = await run(() => putMember(m.id, body))
      setData(d => d && { ...d, items: d.items.map(x => (x.id === r.id ? { ...r, orders: x.orders, spent_cents: x.spent_cents } : x)) })
    } catch (e) {
      if ((e as ApiError).status !== 403) setSheetMsg(errText(e, t))
    } finally { setBusy(false) }
  }

  const online = (m: AdminMember) => m.activity.some(a => isOnline(a, now))
  const when = (a: Activity) => (isOnline(a, now) ? t.online : ago(a.last_seen_at, lang, now, t.justNow) || day(a.last_seen_at))
  const where = (a: Activity) => `${t.apps[a.app] || a.app} · ${t.platforms[a.platform] || a.platform}`
  const close = () => { setOpenId(null); setConfirmBlock(false); setSheetMsg('') }

  const all = data?.items || []
  const items = filter === 'online' ? all.filter(online) : all
  const onlineCount = all.filter(online).length
  const open = all.find(m => m.id === openId) || null
  const self = open?.id === me?.id

  return (
    <>
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.memberSearch} />
        <Chips value={filter} onChange={setFilter} options={[['all', t.all], ['online', t.online], ['admin', t.admins]]} />
      </div>
      {err && <Retry text={err} onRetry={() => setReload(n => n + 1)} />}
      {!data ? (!err && <p className="empty">{t.loading}</p>) : (
        <>
          <p className="adm-count">
            {t.members(data.total)}{data.total > all.length ? ` · ${t.newest(all.length)}` : ''}
            {onlineCount > 0 && <span className="mbr-live"><i className="mbr-dot" aria-hidden="true" />{t.onlineNow(onlineCount)}</span>}
          </p>
          {items.length === 0 ? <p className="empty">{t.noMember}</p> : (
            <div className="mbr-table">
              <div className="mbr-head" aria-hidden="true">
                <span>{t.colMember}</span><span>{t.colActivity}</span><span>{t.colSpent}</span><span>{t.colJoined}</span>
              </div>
              <ul className="mbr-list">
                {items.map(m => {
                  const last = m.activity[0]
                  const live = online(m)
                  return (
                    <li key={m.id}>
                      <button type="button" className={`mbr-row${m.status === 'blocked' ? ' blocked' : ''}`}
                              onClick={() => setOpenId(m.id)} aria-label={t.manage(m.name || m.email)}>
                        <span className="mbr-who">
                          <Avatar m={m} online={live} />
                          <span className="mbr-id">
                            <span className="mbr-name"><b>{m.name || m.email}</b><Badges m={m} /></span>
                            <small>{m.nickname ? `@${m.nickname.replace(/^@/, '')} · ` : ''}{m.email}</small>
                          </span>
                        </span>
                        <span className={`mbr-seen${live ? ' live' : ''}`}>
                          {last ? <><b>{when(last)}</b><small>{where(last)}</small></> : <small>{t.noActivity}</small>}
                        </span>
                        <span className="mbr-spent">{m.orders ? <><b>{eur(m.spent_cents)}</b><small>{t.orders(m.orders)}</small></> : <small>—</small>}</span>
                        <span className="mbr-joined"><b>{day(m.created_at)}</b><small>{t.apps[m.signup_app || ''] || m.signup_app || '—'}</small></span>
                        <svg className="mbr-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6" /></svg>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </>
      )}

      <Modal open={!!open} title={open ? open.name || open.email : ''} onClose={close}>
        {open && (
          <div className="mbr-sheet">
            <div className="mbr-sheet-who">
              <Avatar m={open} online={online(open)} big />
              <div>
                <span className="mbr-name"><Badges m={open} />{self && <span className="mbr-badge">{t.you}</span>}</span>
                <small>{open.nickname ? `@${open.nickname.replace(/^@/, '')} · ` : ''}{open.email}</small>
              </div>
            </div>

            <section>
              <h3>{t.activityTitle}</h3>
              {open.activity.length === 0 ? <p className="muted">{t.noActivity}</p> : (
                <ul className="mbr-apps">
                  {open.activity.map(a => (
                    <li key={`${a.app}-${a.platform}`} className={isOnline(a, now) ? 'live' : ''}>
                      <span>{where(a)}</span><b>{when(a)}</b>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section>
              <h3>{t.accountTitle}</h3>
              <dl className="mbr-facts">
                <div><dt>{t.colJoined}</dt><dd>{day(open.created_at)} · {t.apps[open.signup_app || ''] || open.signup_app || '—'}</dd></div>
                <div><dt>{t.lastLoginAll}</dt><dd>{open.last_login ? day(open.last_login) : t.never}</dd></div>
                <div><dt>{t.colSpent}</dt><dd>{open.orders ? `${eur(open.spent_cents)} · ${t.orders(open.orders)}` : '—'}</dd></div>
              </dl>
            </section>

            <section>
              <div className="mbr-pro">
                <span><b>{t.proGift}</b><small>{t.proGiftHint}</small></span>
                <button type="button" className={`adm-switch${open.pro_gift ? ' on' : ''}`} role="switch" aria-checked={open.pro_gift}
                        aria-label={t.proGift} disabled={busy} onClick={() => apply(open, { pro_gift: !open.pro_gift })} />
              </div>
            </section>

            {sheetMsg && <div className="msg err" role="alert">{sheetMsg}</div>}

            {!open.owner && !self && (confirmBlock ? (
              <div className="mbr-confirm">
                <p>{t.blockText(open.name || open.email)}</p>
                <button type="button" className="btn block danger" disabled={busy}
                        onClick={async () => { await apply(open, { status: 'blocked' }); setConfirmBlock(false) }}>{t.block}</button>
                <button type="button" className="btn ghost block" onClick={() => setConfirmBlock(false)}>{t.cancel}</button>
              </div>
            ) : (
              <div className="mbr-actions">
                <button type="button" className="btn ghost block" disabled={busy}
                        onClick={() => apply(open, { role: open.role === 'admin' ? 'member' : 'admin' })}>{open.role === 'admin' ? t.removeAdmin : t.makeAdmin}</button>
                {open.status === 'blocked'
                  ? <button type="button" className="btn ghost block" disabled={busy} onClick={() => apply(open, { status: 'active' })}>{t.unblock}</button>
                  : <button type="button" className="btn ghost block danger" disabled={busy} onClick={() => setConfirmBlock(true)}>{t.block}</button>}
              </div>
            ))}
          </div>
        )}
      </Modal>
    </>
  )
}
