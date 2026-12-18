// Contestations : un membre conteste un contenu retiré par la modération ; accepter le remet en ligne tel qu'il était.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useI18n } from '../../i18n'
import { Chips, errText, ListState, useAdmin, usePaged } from '../shared'
import { decideAppeal, getAppeals, imageUrl, type Appeal, type AppealStatus } from './api'
import { socialText } from './text'

export default function Appeals() {
  const { t, run, day } = useAdmin()
  const s = socialText(useI18n().lang)
  const [status, setStatus] = useState<AppealStatus>('pending')
  const [counts, setCounts] = useState<Record<string, number>>({})
  const [msg, setMsg] = useState('')
  const list = usePaged(offset => getAppeals(status, offset).then(d => { setCounts(d.counts); return d }), status)
  const n = (k: string) => counts[k] || 0

  const decide = async (a: Appeal, action: 'uphold' | 'reverse') => {
    setMsg('')
    try {
      const r = await run(() => decideAppeal(a.id, action))
      list.update(x => x.id === a.id, { appeal_status: r.appeal_status, decided_at: r.decided_at })
    } catch (e) { setMsg(errText(e, t)) }
  }

  const preview = (a: Appeal) => {
    const x = a.preview
    if (a.kind === 'image') return x.image ? <img className="chk-img" src={imageUrl(x.image)} alt={x.title ?? ''} loading="lazy" /> : <i className="muted">{s.repGone}</i>
    if (a.kind === 'post') return <b>{x.title} <small className="muted">({x.credit_name})</small></b>
    if (a.kind === 'profile') return <span><b>@{x.handle}</b> {x.display_name} <small className="muted">{x.bio}</small></span>
    return <q>{x.body}</q>
  }

  return (
    <>
      <p className="muted">{s.apHint}</p>
      <div className="adm-tools">
        <Chips value={status} onChange={setStatus} options={[['pending', `${s.apPending} ${n('pending')}`],
          ['reversed', `${s.apReversed} ${n('reversed')}`], ['upheld', `${s.apUpheld} ${n('upheld')}`]]} />
      </div>
      {msg && <div className="msg err" role="alert">{msg}</div>}
      <ListState list={list} empty={s.apEmpty}>{items => (
        <ul className="adm-list">
          {items.map(a => (
            <li key={a.id} className="adm-row adm-order">
              <div>{preview(a)}
                <small className="adm-sub muted"><Link to={`/admin/members/${a.user_id}`}>@{a.author ?? '?'}</Link> · {s.apRemoved(day(a.created_at))}</small>
              </div>
              <div className="adm-tags"><span className="adm-tag">{s.repKind[a.kind]}</span><span className="adm-tag danger">{s.repMotive[a.motive] ?? a.motive}</span></div>
              <div className="adm-facts"><q>{a.appeal}</q><small className="muted">{day(a.appeal_at)}</small></div>
              {a.appeal_status === 'pending' ? (
                <div className="adm-actions">
                  <button type="button" className="btn small" onClick={() => decide(a, 'reverse')}>{s.apReverse}</button>
                  <button type="button" className="btn ghost small" onClick={() => decide(a, 'uphold')}>{s.apUphold}</button>
                </div>
              ) : <div className="adm-tags"><span className={`adm-tag${a.appeal_status === 'reversed' ? ' ok' : ''}`}>{a.appeal_status === 'reversed' ? s.apReversed : s.apUpheld}</span></div>}
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
