import { useEffect, useState } from 'react'
import { getHealth, type Health as Data } from './api'
import { Chips, errText, Retry, useAdmin } from './shared'

const PERIODS = ['7', '30', '90'] as const
type Period = typeof PERIODS[number]

export default function Health() {
  const { t, run, day } = useAdmin()
  const [period, setPeriod] = useState<Period>('7')
  const [d, setD] = useState<Data | null>(null)
  const [err, setErr] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    let alive = true
    setErr('')
    run(() => getHealth(Number(period))).then(x => { if (alive) setD(x) }, e => { if (alive) setErr(errText(e, t)) })
    return () => { alive = false }
  }, [period, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  if (err && !d) return <Retry text={err} onRetry={() => setReload(n => n + 1)} />
  if (!d) return <p className="empty">{t.loading}</p>
  const top = d.funnel[0]?.installs || 0
  const peak = Math.max(1, ...d.active.map(a => a.installs))
  return (
    <>
      <div className="adm-tools">
        <Chips value={period} onChange={setPeriod} options={PERIODS.map(p => [p, t.hlDays(Number(p))])} />
      </div>

      <section className="adm-card">
        <h2>{t.hlFunnel}</h2>
        <ol className="adm-top">
          {d.funnel.map(f => (
            <li key={f.name}><span>{t.hlEvents[f.name] || f.name}</span><b>{f.installs}{top ? ` · ${Math.round((f.installs / top) * 100)} %` : ''}</b></li>
          ))}
        </ol>
      </section>

      {d.active.length > 0 && (
        <section className="adm-card">
          <h2>{t.hlActive}</h2>
          <ol className="adm-top">
            {d.active.map(a => (
              <li key={a.day}><span>{day(a.day)}</span><b><meter min={0} max={peak} value={a.installs} aria-label={day(a.day)} /> {a.installs}</b></li>
            ))}
          </ol>
        </section>
      )}

      <section className="adm-card">
        <h2>{t.hlCrashes}</h2>
        {d.crashes.length === 0 ? <p className="muted">{t.hlNoCrash}</p> : (
          <ul className="adm-list">
            {d.crashes.map(c => (
              <li key={c.id} className="adm-row">
                <div><b>{c.message}</b><small className="adm-sub muted">{c.platform} · {c.version} · {day(c.last_at)}</small></div>
                <div className="adm-tags">
                  {c.fatal && <span className="adm-tag">{t.hlFatal}</span>}
                  <span className="adm-tag">{t.hlTimes(c.count)}</span>
                </div>
                {c.stack && <details><summary className="muted">Stack</summary><pre className="adm-pre">{c.stack}</pre></details>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}
