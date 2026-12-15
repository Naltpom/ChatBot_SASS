import { useEffect, useState, type FormEvent } from 'react'
import { createPromo, getPricing, getPromos, patchPromo, putPricing, type Pricing, type Promo, type PromoKind, type PromoScope } from './api'
import { Chips, errText, eur, fromCents, Retry, toCents, useAdmin } from './shared'

type Msg = { ok: boolean; text: string } | null
const FIELDS = ['unit_price_cents', 'bundle_price_cents', 'sub_weekly_cents', 'sub_monthly_cents', 'sub_yearly_cents'] as const

function PricingForm() {
  const { t, run } = useAdmin()
  const [v, setV] = useState<Record<(typeof FIELDS)[number], string> | null>(null)
  const [msg, setMsg] = useState<Msg>(null)
  const [busy, setBusy] = useState(false)
  const fill = (p: Pricing) => setV(Object.fromEntries(FIELDS.map(f => [f, fromCents(p[f])])) as Record<(typeof FIELDS)[number], string>)
  useEffect(() => { run(getPricing).then(fill, e => setMsg({ ok: false, text: errText(e, t) })) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!v) return
    const c = Object.fromEntries(FIELDS.map(f => [f, v[f].trim() === '' ? null : toCents(v[f])])) as Record<(typeof FIELDS)[number], number | null>
    if (FIELDS.some(f => Number.isNaN(c[f]) || (f !== 'bundle_price_cents' && c[f] === null))) { setMsg({ ok: false, text: t.badAmount }); return }
    setBusy(true); setMsg(null)
    try {
      fill(await run(() => putPricing(c as Omit<Pricing, 'currency'>)))
      setMsg({ ok: true, text: t.pricesSaved })
    } catch (err) { setMsg({ ok: false, text: errText(err, t) }) } finally { setBusy(false) }
  }

  return (
    <form className="adm-card adm-form" onSubmit={save}>
      <h2>{t.pricesTitle}</h2>
      <p className="muted">{t.pricesHint}</p>
      {v ? FIELDS.map(f => (
        <label key={f}>
          <span>{t.priceField[f]}</span>
          <input type="text" inputMode="decimal" value={v[f]} onChange={e => setV({ ...v, [f]: e.target.value })} placeholder={f === 'bundle_price_cents' ? t.noBundle : ''} />
        </label>
      )) : !msg && <p className="muted">{t.loading}</p>}
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
      <div><button type="submit" className="btn small" disabled={!v || busy}>{t.save}</button></div>
    </form>
  )
}

const EMPTY = { code: '', value: '', maxUses: '', expires: '', note: '', trialDays: '' }

function Promos() {
  const { t, run, day } = useAdmin()
  const [promos, setPromos] = useState<Promo[] | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [f, setF] = useState(EMPTY)
  const [kind, setKind] = useState<PromoKind>('percent')
  const [scope, setScope] = useState<PromoScope>('sheet')
  const [msg, setMsg] = useState<Msg>(null)
  const load = () => { setLoadErr(''); run(getPromos).then(setPromos, e => setLoadErr(errText(e, t))) }
  useEffect(load, []) // eslint-disable-line react-hooks/exhaustive-deps
  const put = (p: Promo) => setPromos(prev => prev && prev.map(x => (x.id === p.id ? p : x)))

  const create = async (e: FormEvent) => {
    e.preventDefault()
    setMsg(null)
    const value = kind === 'amount' ? toCents(f.value) : parseInt(f.value, 10)
    if (!f.code.trim() || !(value > 0)) { setMsg({ ok: false, text: t.promoNeeds }); return }
    try {
      const p = await run(() => createPromo({
        code: f.code.trim(), kind, value, max_uses: f.maxUses ? parseInt(f.maxUses, 10) : null,
        expires_at: f.expires ? new Date(`${f.expires}T23:59:59`).toISOString() : null, note: f.note.trim() || null,
        trial_days: kind !== 'trial' && f.trialDays ? parseInt(f.trialDays, 10) : null, applies_to: kind === 'trial' ? 'sub' : scope,
      }))
      setPromos(prev => [p, ...(prev || [])])
      setF(EMPTY)
    } catch (err) { setMsg({ ok: false, text: errText(err, t) }) }
  }
  const toggle = async (p: Promo) => {
    put({ ...p, active: !p.active })
    try { put(await run(() => patchPromo(p.id, { active: !p.active }))) }
    catch (err) { put(p); setMsg({ ok: false, text: errText(err, t) }) }
  }
  const input = (k: keyof typeof EMPTY, label: string, extra: Partial<React.InputHTMLAttributes<HTMLInputElement>> = {}) => (
    <label><span>{label}</span><input type="text" value={f[k]} onChange={e => setF({ ...f, [k]: k === 'code' ? e.target.value.toUpperCase() : e.target.value })} {...extra} /></label>
  )

  return (
    <>
      <form className="adm-card adm-form adm-grid" onSubmit={create}>
        <h2>{t.promoNew}</h2>
        {input('code', t.promoCode, { placeholder: 'NOEL20', pattern: '[A-Za-z0-9_-]{2,40}' })}
        <label><span>{t.promoKind}</span><Chips value={kind} onChange={setKind} options={[['percent', '%'], ['amount', '€'], ['trial', t.promoTrial]]} /></label>
        {input('value', kind === 'percent' ? t.promoPercent : kind === 'amount' ? t.promoAmount : t.promoTrialDays, { inputMode: 'decimal' })}
        {kind !== 'trial' && <label><span>{t.promoScope}</span><Chips value={scope} onChange={setScope} options={[['sheet', t.scope.sheet], ['sub', t.scope.sub], ['both', t.scope.both]]} /></label>}
        {kind !== 'trial' && input('trialDays', t.promoAlsoTrial, { inputMode: 'numeric', placeholder: '—' })}
        {input('maxUses', t.promoMax, { inputMode: 'numeric', placeholder: '∞' })}
        {input('expires', t.promoUntil, { type: 'date' })}
        {input('note', t.promoNote)}
        {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
        <div><button type="submit" className="btn small">{t.promoCreate}</button></div>
      </form>
      {loadErr && !promos ? <Retry text={loadErr} onRetry={load} /> : !promos ? <p className="empty">{t.loading}</p> : promos.length === 0 ? <p className="empty">{t.noPromo}</p> : (
        <div className="adm-scroll">
          <table className="adm-table">
            <thead><tr><th>{t.promoCode}</th><th>{t.promoDiscount}</th><th>{t.promoUses}</th><th>{t.promoEnd}</th><th>{t.promoNote}</th><th>{t.promoActive}</th></tr></thead>
            <tbody>
              {promos.map(p => (
                <tr key={p.id}>
                  <th scope="row"><b>{p.code}</b>{!p.usable && <small className="muted"> · {t.unusable}</small>}</th>
                  <td data-label={t.promoDiscount}>{p.kind === 'percent' ? `${p.value} %` : p.kind === 'trial' ? t.trialDays(p.value) : eur(p.value)}
                    {p.trial_days ? ` + ${t.trialDays(p.trial_days)}` : ''}<small className="adm-sub muted">{t.scope[p.applies_to]}</small></td>
                  <td data-label={t.promoUses}>{p.uses}{p.max_uses != null ? ` / ${p.max_uses}` : ''}</td>
                  <td data-label={t.promoEnd}>{day(p.expires_at)}</td>
                  <td data-label={t.promoNote}>{p.note || '—'}</td>
                  <td data-label={t.promoActive}><button type="button" className={`adm-switch${p.active ? ' on' : ''}`} role="switch" aria-checked={p.active} aria-label={`${t.promoActive} : ${p.code}`} onClick={() => toggle(p)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}

export default function Prices() {
  return <><PricingForm /><Promos /></>
}
