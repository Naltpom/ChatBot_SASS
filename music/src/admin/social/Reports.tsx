import { useState } from 'react'
import { useI18n } from '../../i18n'
import { Chips, errText, ListState, useAdmin, usePaged } from '../shared'
import { getReports, imageUrl, resolveReport, type Report, type ReportStatus } from './api'
import { socialText } from './text'

export default function Reports() {
  const { t, run, day } = useAdmin()
  const s = socialText(useI18n().lang)
  const [status, setStatus] = useState<ReportStatus>('open')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState('')
  const list = usePaged(offset => getReports(status, offset).then(d => { setCounts(d.counts); return d }), status)
  const n = (k: string) => counts[k] || 0

  const resolve = async (r: Report, action: 'hide' | 'dismiss') => {
    setMsg('')
    try {
      await run(() => resolveReport(r.id, action))
      list.update(x => x.id === r.id, { status: action === 'hide' ? 'hidden' : 'dismissed' })
    } catch (e) { setMsg(errText(e, t)) }
  }

  const preview = (r: Report) => {
    const x = r.target
    if (x.gone) return <i className="muted">{s.repGone}</i>
    if (r.kind === 'image') return x.image ? <img className="chk-img" src={imageUrl(x.image)} alt={x.title ?? ''} loading="lazy" /> : <i className="muted">{s.repGone}</i>
    if (r.kind === 'post') return <b>{x.title} <small className="muted">({x.credit_name})</small></b>
    if (r.kind === 'profile') return <span><b>@{x.handle}</b> {x.display_name} <small className="muted">{x.bio}</small></span>
    return <q>{x.body}</q>
  }

  return (
    <>
      <p className="muted">{s.repHint}</p>
      <div className="adm-tools">
        <Chips value={status} onChange={setStatus} options={[['open', `${s.repOpen} ${n('open')}`],
          ['hidden', `${s.repHidden} ${n('hidden')}`], ['dismissed', `${s.repDismissed} ${n('dismissed')}`]]} />
      </div>
      {msg && <div className="msg err" role="alert">{msg}</div>}
      <ListState list={list} empty={s.noReports}>{items => (
        <ul className="adm-list">
          {items.map(r => (
            <li key={r.id} className="adm-row adm-order">
              <div>{preview(r)}<small className="adm-sub muted">{s.repAuthor(r.author)} · {s.repBy(r.reporter)} · {day(r.created_at)}</small></div>
              <div className="adm-tags"><span className="adm-tag">{s.repKind[r.kind]}</span>
                <span className={`adm-tag${r.motive === 'other' ? '' : ' danger'}`}>{s.repMotive[r.motive] ?? r.motive}</span></div>
              <div className="adm-facts">{r.reason && <span>{r.reason}</span>}</div>
              {r.status === 'open' && (
                <div className="adm-actions">
                  <button type="button" className="btn small" onClick={() => resolve(r, 'hide')}>{s.repHide}</button>
                  <button type="button" className="btn ghost small" onClick={() => resolve(r, 'dismiss')}>{s.repDismiss}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
