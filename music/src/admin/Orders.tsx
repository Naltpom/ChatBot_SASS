import { useState } from 'react'
import { getOrders, resendOrder, type AdminOrder } from './api'
import { Chips, errText, eur, ListState, useAdmin, usePaged } from './shared'

type Status = 'paid' | 'pending' | 'all'
const TONE: Record<string, string> = { paid: ' ok', failed: ' danger', disputed: ' danger' }

export default function Orders() {
  const { t, run, day } = useAdmin()
  const [status, setStatus] = useState<Status>('paid')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const list = usePaged(offset => getOrders({ status: status === 'all' ? undefined : status, offset }), status)

  const resend = async (o: AdminOrder) => {
    setBusy(o.id); setMsg(null)
    try {
      await run(() => resendOrder(o.id))
      list.update(x => x.id === o.id, { emailed_at: new Date().toISOString() })
      setMsg({ ok: true, text: t.resent(o.email || '') })
    } catch (e) { setMsg({ ok: false, text: errText(e, t) }) } finally { setBusy(null) }
  }

  return (
    <>
      <div className="adm-tools">
        <Chips value={status} onChange={setStatus} options={[['paid', t.paid], ['pending', t.pending], ['all', t.all]]} />
      </div>
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
      <ListState list={list} empty={t.noOrder}>{items => (
        <ul className="adm-list">
          {items.map(o => (
            <li key={o.id} className="adm-row adm-order">
              <div>
                <b>{o.email || '—'}</b>
                {o.instagram_username && <small className="muted"> @{o.instagram_username}{o.instagram_status ? ` · ${t.igStatus[o.instagram_status] || o.instagram_status}` : ''}</small>}
                <small className="adm-sub muted">{day(o.created_at)} · {o.public_id.slice(0, 8)}{o.user_id ? ` · ${t.withAccount}` : ''}</small>
              </div>
              <div className="adm-tags">
                <span className={`adm-tag${TONE[o.status] || ''}`}>{t.orderStatus[o.status] || o.status}</span>
                {o.granted && <span className="adm-tag admin">{t.gift}</span>}
              </div>
              <div className="adm-facts">
                {o.item_links.map((l, i) => <a key={i} href={l.url} target="_blank" rel="noreferrer">{l.label}</a>)}
                <span><b>{eur(o.amount_cents)}</b>{o.discount_cents ? ` · −${eur(o.discount_cents)}${o.promo_code ? ` (${o.promo_code})` : ''}` : ''}</span>
                {o.status === 'paid' && <span className="muted">{o.emailed_at ? t.emailedOn(day(o.emailed_at)) : t.notEmailed}</span>}
              </div>
              {o.status === 'paid' && o.email && (
                <div className="adm-actions">
                  <button type="button" className="btn ghost small" disabled={busy === o.id} onClick={() => resend(o)}>{t.resend}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
