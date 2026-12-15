import { Fragment, useEffect, useState } from 'react'
import { getTrackDetail, getTracking, type TrackDetail } from './api'
import { errText, eur, ListState, useAdmin, usePaged } from './shared'

const FUNNEL = ['landing', 'page', 'play', 'add_to_cart', 'checkout_open', 'checkout', 'purchase'] as const

function Detail({ code }: { code: string }) {
  const { t, run } = useAdmin()
  const [d, setD] = useState<TrackDetail | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { run(() => getTrackDetail(code)).then(setD, e => setErr(errText(e, t))) }, [code]) // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <div className="msg err">{err}</div>
  if (!d) return <p className="muted">{t.loading}</p>
  const time = (iso: string) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  return (
    <div className="adm-owners">
      <ol className="adm-events">
        {d.events.map((e, i) => <li key={i}><small className="muted">{time(e.at)}</small> <b>{t.kind[e.kind] || e.kind}</b> {e.path && <code>{e.path}</code>}</li>)}
      </ol>
      {d.orders.map(o => <p key={o.public_id}>{t.orderStatus[o.status] || o.status} · {eur(o.amount_cents)}{o.promo_code ? ` · ${o.promo_code}` : ''}</p>)}
    </div>
  )
}

export default function Links() {
  const { t, day } = useAdmin()
  const [sent, setSent] = useState<number | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const list = usePaged(offset => getTracking({ offset }).then(d => {
    setSent(d.links_sent)
    return { total: d.links_with_visits, next_offset: d.next_offset, items: d.rows }
  }), '')
  return (
    <>
      <p className="muted">{t.linksHint}{sent != null ? ` ${t.linksSent(sent, list.total)}` : ''}</p>
      <ListState list={list} empty={t.noLink}>{items => (
        <div className="adm-scroll">
          <table className="adm-table">
            <thead><tr><th>{t.colWho}</th><th>{t.colSheet}</th><th>{t.colGroup}</th><th>{t.colVisits}</th><th>{t.colFunnel}</th><th>{t.colResult}</th><th>{t.colLast}</th></tr></thead>
            <tbody>
              {items.map(r => (
                <Fragment key={r.code}>
                  <tr>
                    <td><button type="button" className="linkish" aria-expanded={open === r.code} onClick={() => setOpen(open === r.code ? null : r.code)}>
                      {r.instagram ? `@${r.instagram}` : r.code}</button><small className="adm-sub muted">{r.source || ''}</small></td>
                    <td data-label={t.colSheet}>{r.sheet ? <a href={r.sheet.url} target="_blank" rel="noreferrer">{r.sheet.title}</a> : '—'}</td>
                    <td data-label={t.colGroup}>{r.variant === 'sub' ? 'B' : r.variant === 'sheet' ? 'A' : '—'}</td>
                    <td data-label={t.colVisits}>{r.visits}</td>
                    <td data-label={t.colFunnel}><span className="adm-funnel">{FUNNEL.filter(k => r.kinds[k]).map(k => <span key={k} className="adm-tag">{t.kind[k]} {r.kinds[k]}</span>)}</span></td>
                    <td data-label={t.colResult}>{r.orders ? `${r.orders} · ${eur(r.revenue_cents)}` : ''}{r.subscription ? ` ${t.subStatus(r.subscription)}` : ''}{!r.orders && !r.subscription ? '—' : ''}</td>
                    <td data-label={t.colLast}>{day(r.last_at)}</td>
                  </tr>
                  {open === r.code && <tr className="adm-open"><td colSpan={7}><Detail code={r.code} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}</ListState>
    </>
  )
}
