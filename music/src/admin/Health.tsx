import { useEffect, useState } from 'react'
import { getHealth, getReleases, putRelease, type Health as Data, type Releases, type Store } from './api'
import { Chips, errText, Retry, useAdmin } from './shared'

const PERIODS = ['7', '30', '90'] as const
const STORES: Store[] = ['android', 'ios']

/** Dernier build publié sur chaque store : l'app propose la mise à jour quand le sien est plus ancien. À changer une
 * fois le build réellement disponible pour tous sur le store. */
function StoreBuilds() {
  const { t, run } = useAdmin()
  const [v, setV] = useState<Record<Store, string> | null>(null)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const fill = (r: Releases) => setV({ android: String(r.android?.build ?? ''), ios: String(r.ios?.build ?? '') })
  useEffect(() => { run(getReleases).then(fill, e => setMsg({ ok: false, text: errText(e, t) })) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (store: Store) => {
    const build = Number(v?.[store])
    if (!Number.isInteger(build) || build < 1) { setMsg({ ok: false, text: t.hlBadBuild }); return }
    setBusy(true); setMsg(null)
    try {
      fill(await run(() => putRelease(store, build, '')))
      setMsg({ ok: true, text: t.hlBuildSaved })
    } catch (e) { setMsg({ ok: false, text: errText(e, t) }) } finally { setBusy(false) }
  }

  return (
    <section className="adm-card adm-form">
      <h2>{t.hlStores}</h2>
      <p className="muted">{t.hlStoresHint}</p>
      {v ? STORES.map(s => (
        <label key={s}>
          <span>{t.hlStore[s]}</span>
          <span className="adm-tools">
            <input type="text" inputMode="numeric" value={v[s]} onChange={e => setV({ ...v, [s]: e.target.value })} />
            <button type="button" className="btn small" disabled={busy} onClick={() => void save(s)}>{t.save}</button>
          </span>
        </label>
      )) : !msg && <p className="muted">{t.loading}</p>}
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
    </section>
  )
}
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
      <StoreBuilds />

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
