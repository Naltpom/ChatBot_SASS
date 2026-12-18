import { Fragment, useEffect, useRef, useState, type FormEvent } from 'react'
import { getOwners, getPricing, getSheets, grantSheet, patchSheet, revokeGrant, uploadCover, type AdminSheet, type Owner } from './api'
import { SheetVideos } from './SheetVideos'
import { Chips, Debounced, errText, eur, fromCents, ListState, toCents, useAdmin, usePaged } from './shared'

type Status = 'all' | 'published' | 'private'

/** Prix propre modifié dans sa cellule : Entrée enregistre (vide = prix général), Échap annule. */
function PriceCell({ s, onSave }: { s: AdminSheet; onSave: (cents: number | null) => Promise<void> }) {
  const { t } = useAdmin()
  const [value, setValue] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (value === null) return (
    <button type="button" className="linkish" onClick={() => setValue(fromCents(s.price_cents))} title={t.priceEdit}>
      {eur(s.effective_price_cents)}{s.price_cents != null && <small> · {t.priceOwn}</small>}
    </button>
  )
  const commit = async (e: FormEvent) => {
    e.preventDefault()
    const cents = value.trim() === '' ? null : toCents(value)
    if (Number.isNaN(cents)) return
    setBusy(true)
    try { await onSave(cents); setValue(null) } catch { /* message affiché par la liste */ } finally { setBusy(false) }
  }
  return (
    <form className="adm-inline" onSubmit={commit}>
      <input type="text" inputMode="decimal" autoFocus value={value} disabled={busy} placeholder={t.priceGeneral} aria-label={t.priceEdit}
             onChange={e => setValue(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') setValue(null) }} />
      <button type="submit" className="btn small" disabled={busy}>OK</button>
    </form>
  )
}

/** Qui possède la partition (achats et dons) ; la donner à une adresse ; retirer un don. */
function Owners({ sheet, onCount }: { sheet: AdminSheet; onCount: (n: number) => void }) {
  const { t, run, day } = useAdmin()
  const [owners, setOwners] = useState<Owner[] | null>(null)
  const [email, setEmail] = useState('')
  const [mail, setMail] = useState(true)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const load = () => run(() => getOwners(sheet.id)).then(o => { setOwners(o); onCount(o.length) })
  useEffect(() => { load().catch(e => setMsg({ ok: false, text: errText(e, t) })) }, [sheet.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const act = async (fn: () => Promise<string | null>) => {
    setBusy(true); setMsg(null)
    try { const text = await fn(); await load(); if (text) setMsg({ ok: true, text }) }
    catch (e) { setMsg({ ok: false, text: errText(e, t) }) }
    finally { setBusy(false) }
  }
  const give = (e: FormEvent) => {
    e.preventDefault()
    act(async () => {
      const r = await run(() => grantSheet(sheet.id, email.trim(), mail))
      setEmail('')
      return t.granted(r.email, r.has_account, r.emailed)
    })
  }
  return (
    <div className="adm-owners">
      {owners === null ? <p className="muted">{t.loading}</p> : owners.length === 0 ? <p className="muted">{t.noOwner}</p> : (
        <ul>
          {owners.map(o => (
            <li key={o.item_id}>
              <span className={`adm-tag${o.source === 'grant' ? ' admin' : ' ok'}`}>{o.source === 'grant' ? t.gift : `${t.purchase} · ${eur(o.amount_cents)}`}</span>
              <span>{o.name ? `${o.name} · ` : ''}{o.email || '—'}</span>
              <small className="muted">{o.has_account ? t.withAccount : t.noAccount} · {day(o.at)}</small>
              {o.source === 'grant' && <button type="button" className="linkish" disabled={busy}
                                               onClick={() => act(async () => { await run(() => revokeGrant(sheet.id, o.order_id)); return null })}>{t.revoke}</button>}
            </li>
          ))}
        </ul>
      )}
      <form className="adm-inline" onSubmit={give}>
        <input type="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder={t.grantEmail} aria-label={t.grantEmail} />
        <label><input type="checkbox" checked={mail} onChange={e => setMail(e.target.checked)} /> {t.grantMail}</label>
        <button type="submit" className="btn small" disabled={busy || !email.trim()}>{t.grant}</button>
      </form>
      {msg && <div className={`msg ${msg.ok ? 'ok' : 'err'}`} role="status">{msg.text}</div>}
    </div>
  )
}

export default function Sheets() {
  const { t, run, day } = useAdmin()
  const [status, setStatus] = useState<Status>('all')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<number | null>(null)
  const [videos, setVideos] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const list = usePaged(offset => getSheets({ q, status: status === 'all' ? undefined : status, offset }), `${status}|${q}`)
  const same = (id: number) => (x: AdminSheet) => x.id === id
  const unit = useRef<number | null>(null)
  useEffect(() => { run(getPricing).then(p => { unit.current = p.unit_price_cents }, () => {}) }, [run])

  const patch = async (s: AdminSheet, body: Parameters<typeof patchSheet>[1]) => {
    setErr('')
    try {
      const r = await run(() => patchSheet(s.id, body))
      list.update(same(s.id), { published: r.published, price_cents: r.price_cents,
        effective_price_cents: r.price_cents ?? unit.current ?? s.effective_price_cents })
    } catch (e) { setErr(errText(e, t)); throw e }
  }

  const cover = async (s: AdminSheet, file: File) => {
    setErr('')
    try {
      const r = await run(() => uploadCover(s.id, file))
      list.update(same(s.id), { cover: r.cover })
    } catch (e) { setErr(errText(e, t)) }
  }

  return (
    <>
      <div className="adm-tools">
        <Debounced value={q} onChange={setQ} placeholder={t.sheetSearch} />
        <Chips value={status} onChange={setStatus} options={[['all', t.all], ['published', t.onSale], ['private', t.private]]} />
      </div>
      {err && <div className="msg err" role="alert">{err}</div>}
      <ListState list={list} empty={t.noSheet}>{items => (
        <div className="adm-scroll">
          <table className="adm-table">
            <thead><tr><th><span className="sr-only">{t.colPreview}</span></th><th>{t.colPiece}</th><th>{t.colRights}</th><th>{t.colOnSale}</th><th>{t.colPrice}</th><th>{t.colSales}</th><th>{t.colOwners}</th><th>{t.colLikes}</th><th>{t.colReleased}</th></tr></thead>
            <tbody>
              {items.map(s => (
                <Fragment key={s.id}>
                  <tr>
                    <td className="adm-cell-thumb">
                      <label className="adm-cover" title={t.changeCover(s.piece_title)}>
                        <img className="adm-thumb" src={s.cover ?? s.preview} alt="" loading="lazy" width={40} height={52} />
                        <input type="file" accept="image/*" className="sr-only" aria-label={t.changeCover(s.piece_title)}
                               onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void cover(s, f) }} />
                      </label>
                    </td>
                    <td>
                      <a href={s.url} target="_blank" rel="noreferrer"><b>{s.piece_title}</b></a> · {s.instrument_label}
                      <small className="muted adm-sub">{s.composer || '—'} · {t.pages(s.pages)}{s.has_notes ? ` · ${t.player}` : ''} · {s.source_ref}
                        {s.reel_url && <> · <a href={s.reel_url} target="_blank" rel="noreferrer">Reel</a></>}
                        {' · '}<button type="button" className="linkish" aria-expanded={videos === s.id}
                                       onClick={() => setVideos(videos === s.id ? null : s.id)}>{t.videos(s.videos.length)}</button></small>
                    </td>
                    <td data-label={t.colRights}><span className={`adm-tag${s.public_domain ? ' ok' : ''}`}>{s.public_domain ? t.publicDomain : (s.rights || t.protected)}</span></td>
                    <td data-label={t.colOnSale}>
                      <button type="button" className={`adm-switch${s.published ? ' on' : ''}`} role="switch" aria-checked={s.published}
                              aria-label={`${t.colOnSale} : ${s.piece_title}`}
                              onClick={() => { list.update(same(s.id), { published: !s.published }); patch(s, { published: !s.published }).catch(() => list.update(same(s.id), { published: s.published })) }} />
                    </td>
                    <td data-label={t.colPrice}><PriceCell s={s} onSave={c => patch(s, c === null ? { reset_price: true } : { price_cents: c })} /></td>
                    <td data-label={t.colSales}>{s.sales ? `${s.sales} · ${eur(s.revenue_cents)}` : '—'}</td>
                    <td data-label={t.colOwners}><button type="button" className="linkish" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>{s.owners} {open === s.id ? '▴' : '▾'}</button></td>
                    <td data-label={t.colLikes}>{s.likes ?? '—'}</td>
                    <td data-label={t.colReleased}>{day(s.released_at)}</td>
                  </tr>
                  {videos === s.id && <tr className="adm-open"><td colSpan={9}><SheetVideos sheet={s} onSaved={v => list.update(same(s.id), { videos: v })} /></td></tr>}
                  {open === s.id && <tr className="adm-open"><td colSpan={9}><Owners sheet={s} onCount={n => list.update(same(s.id), { owners: n })} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}</ListState>
    </>
  )
}
