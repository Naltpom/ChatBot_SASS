import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getOverview, type Overview as Data } from './api'
import { errText, eur, Retry, Stat, useAdmin } from './shared'

const pct = (n: number, d: number) => (d ? ` (${Math.round((n / d) * 100)} %)` : '')

export default function Overview() {
  const { t, run } = useAdmin()
  const [d, setD] = useState<Data | null>(null)
  const [err, setErr] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    let alive = true
    setErr('')
    run(getOverview).then(x => { if (alive) setD(x) }, e => { if (alive) setErr(errText(e, t)) })
    return () => { alive = false }
  }, [reload]) // eslint-disable-line react-hooks/exhaustive-deps

  if (err && !d) return <Retry text={err} onRetry={() => setReload(n => n + 1)} />
  if (!d) return <p className="empty">{t.loading}</p>
  const subs = d.subscriptions
  return (
    <>
      <div className="adm-stats">
        <Stat label={t.stOnSale} value={d.sheets.published} sub={t.stPrivate(d.sheets.private)} />
        <Stat label={t.stOrders} value={d.orders.paid} sub={t.st30d(String(d.orders.paid_30d))} />
        <Stat label={t.stRevenue} value={eur(d.revenue_cents.total)} sub={t.st30d(eur(d.revenue_cents.last_30d))} />
        <Stat label={t.stSubscribers} value={(subs.active || 0) + (subs.trialing || 0)} sub={t.stSubsSub(subs.trialing || 0, subs.canceled || 0)} />
        <Stat label={t.stAccounts} value={d.accounts.using_music} sub={t.stAccountsSub(d.accounts.signed_up_on_music, d.reviews)} />
      </div>

      <section className="adm-card">
        <h2>{t.abTitle}</h2>
        <div className="adm-scroll">
          <table className="adm-table">
            <thead><tr><th>{t.abGroup}</th><th>{t.abLinks}</th><th>{t.abVisited}</th><th>{t.abOrders}</th><th>{t.abSubs}</th></tr></thead>
            <tbody>
              {(['sheet', 'sub'] as const).map(v => {
                const x = d.ab[v]
                return (
                  <tr key={v}>
                    <th scope="row">{v === 'sheet' ? t.abA : t.abB}</th>
                    <td data-label={t.abLinks}>{x.links}</td>
                    <td data-label={t.abVisited}>{x.visited}{pct(x.visited, x.links)}</td>
                    <td data-label={t.abOrders}>{x.orders ? `${x.orders} · ${eur(x.orders_cents)}` : '—'}</td>
                    <td data-label={t.abSubs}>{x.subscriptions.trialing || 0} / {x.subscriptions.active || 0} / {x.subscriptions.canceled || 0}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      {d.top_sheets.length > 0 && (
        <section className="adm-card">
          <h2>{t.topTitle}</h2>
          <ol className="adm-top">
            {d.top_sheets.map(s => <li key={s.id}><span>{s.title}</span><b>{t.sales(s.sales)} · {eur(s.revenue_cents)}</b></li>)}
          </ol>
          <Link to="/admin/sheets">{t.tabs.sheets} →</Link>
        </section>
      )}
    </>
  )
}
