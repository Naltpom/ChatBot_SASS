// Les comptes de music.chapote.fr (adhésion « music ») : une liste à parcourir, une fiche pour agir. Le propriétaire de
// la plateforme est admin partout, sans action possible sur son rôle ni son accès.
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAuth } from '../auth'
import { ApiError } from '../api'
import { useI18n } from '../i18n'
import { Modal } from '../components/ui'
import { getMembers, putMember, type AdminMember, type GiftPlan } from './api'
import { ago, appVersion, isOnline, type Activity } from './activity'
import { Chips, Debounced, errText, eur, Retry, useAdmin } from './shared'
import MemberModeration from './social/MemberModeration'
import { socialText } from './social/text'

type Change = { status?: 'active' | 'blocked'; role?: 'member' | 'admin'; gift?: { plan: GiftPlan | null; ends_at?: string | null } }
type Filter = 'all' | 'online' | 'admin'
type PlanFilter = 'any' | 'free' | GiftPlan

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
      {m.plan && <span className="mbr-badge pro">{m.plan === 'creator' ? t.giftCreator : t.giftPlayer}</span>}
    </>
  )
}

/** Pseudo de l'app Ghost Hands, sinon surnom du compte Chapote. */
const pseudo = (m: AdminMember) => m.handle || m.nickname?.replace(/^@/, '') || ''

/** Date locale (AAAA-MM-JJ) d'une échéance, et échéance en fin de cette journée locale. */
const localDay = (iso: string) => { const d = new Date(iso); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10) }
const endOfDay = (day: string) => new Date(`${day}T23:59:59`).toISOString()
/** Un don dont l'échéance est passée ne donne plus rien : il s'affiche comme « Aucun » et se redonne sans date. */
const liveGift = (m: AdminMember) => (m.gift && (!m.gift.ends_at || Date.parse(m.gift.ends_at) > Date.now()) ? m.gift : null)

function GiftEditor({ m, busy, onChange }: { m: AdminMember; busy: boolean; onChange: (gift: { plan: GiftPlan | null; ends_at?: string | null }) => void }) {
  const { t, day } = useAdmin()
  const gift = liveGift(m)
  const plan = gift?.plan ?? 'none'
  const until = gift?.ends_at ? localDay(gift.ends_at) : ''
  return (
    <div className="mbr-gift">
      <h3>{t.giftTitle}</h3>
      {gift && <p className="mbr-gift-since">{t.giftSince(gift.plan === 'creator' ? t.giftCreator : t.giftPlayer, day(gift.since),
        gift.ends_at ? t.giftEnds(day(gift.ends_at)) : t.giftForever)}</p>}
      <Chips<'none' | GiftPlan> value={plan} options={[['none', t.giftNone], ['player', t.giftPlayer], ['creator', t.giftCreator]]}
             onChange={v => { if (!busy && v !== plan) onChange(v === 'none' ? { plan: null } : { plan: v, ends_at: gift?.ends_at ?? null }) }} />
      <label className="mbr-gift-until">
        <span>{t.giftUntil}</span>
        <input type="date" value={until} disabled={busy || !gift} min={localDay(new Date().toISOString())}
               onChange={e => gift && onChange({ plan: gift.plan, ends_at: e.target.value ? endOfDay(e.target.value) : null })} />
      </label>
    </div>
  )
}

export default function Members() {
  const { memberId } = useParams()
  return memberId ? <MemberModeration id={Number(memberId)} /> : <MemberList />
}

function MemberList() {
  const { t, run, day } = useAdmin()
  const { lang } = useI18n()
  const s = socialText(lang)
  const { me } = useAuth()
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [plan, setPlan] = useState<PlanFilter>('any')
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
  const where = (a: Activity, m: AdminMember) => `${t.apps[a.app] || a.app} · ${t.platforms[a.platform] || a.platform}${
    a.app === 'ghosthands' ? ` · ${appVersion(m.app_versions[a.platform]) || t.versionUnknown}` : ''}`
  const close = () => { setOpenId(null); setConfirmBlock(false); setSheetMsg('') }

  const all = data?.items || []
  const items = all.filter(m => (filter !== 'online' || online(m)) && (plan === 'any' || (m.plan ?? 'free') === plan))
  const onlineCount = all.filter(online).length
  const open = all.find(m => m.id === openId) || null
  const self = open?.id === me?.id

  return (
    <>
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.memberSearch} />
        <Chips value={filter} onChange={setFilter} options={[['all', t.all], ['online', t.online], ['admin', t.admins]]} />
        <Chips value={plan} onChange={setPlan} options={[['any', t.planAny], ['free', t.planFree], ['player', t.giftPlayer], ['creator', t.giftCreator]]} />
      </div>
      {err && <Retry text={err} onRetry={() => setReload(n => n + 1)} />}
      {!data ? (!err && <p className="empty">{t.loading}</p>) : (
        <>
          <p className="adm-count">
            {filter === 'all' && plan === 'any' ? t.members(data.total) : t.members(items.length)}{data.total > all.length ? ` · ${t.newest(all.length)}` : ''}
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
                            <small>{pseudo(m) ? `@${pseudo(m)} · ` : ''}{m.email}</small>
                          </span>
                        </span>
                        <span className={`mbr-seen${live ? ' live' : ''}`}>
                          {last ? <><b>{when(last)}</b><small>{where(last, m)}</small></> : <small>{t.noActivity}</small>}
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
                <small>{pseudo(open) ? `@${pseudo(open)} · ` : ''}{open.email}</small>
              </div>
            </div>

            <section>
              <h3>{t.activityTitle}</h3>
              {open.activity.length === 0 ? <p className="muted">{t.noActivity}</p> : (
                <ul className="mbr-apps">
                  {open.activity.map(a => (
                    <li key={`${a.app}-${a.platform}`} className={isOnline(a, now) ? 'live' : ''}>
                      <span>{where(a, open)}</span><b>{when(a)}</b>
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

            <Link to={`/admin/members/${open.id}`} className="btn ghost block">{s.modOpen}</Link>

            <section>
              <GiftEditor m={open} busy={busy} onChange={gift => apply(open, { gift })} />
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
