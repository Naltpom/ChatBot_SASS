import { useState } from 'react'
import { Stars } from '../components/ui'
import { getReviews, patchReview, type AdminReview } from './api'
import { errText, ListState, useAdmin, usePaged } from './shared'

export default function Reviews() {
  const { t, run, day } = useAdmin()
  const [err, setErr] = useState('')
  const list = usePaged(offset => getReviews({ offset }), '')
  const toggle = async (r: AdminReview) => {
    setErr('')
    list.update(x => x.id === r.id, { hidden: !r.hidden })
    try { await run(() => patchReview(r.id, !r.hidden)) }
    catch (e) { list.update(x => x.id === r.id, { hidden: r.hidden }); setErr(errText(e, t)) }
  }
  return (
    <>
      <p className="muted">{t.reviewsHint}</p>
      {err && <div className="msg err" role="alert">{err}</div>}
      <ListState list={list} empty={t.noReview}>{items => (
        <ul className="adm-list">
          {items.map(r => (
            <li key={r.id} className={`adm-row adm-review${r.hidden ? ' blocked' : ''}`}>
              <div>
                <Stars value={r.rating} small label={`${r.rating}/5`} />
                <b>{r.sheet}</b>
                <small className="adm-sub muted">{r.user} · {day(r.date)}</small>
              </div>
              <p>{r.comment || <span className="muted">{t.noComment}</span>}</p>
              <div className="adm-actions">
                {r.hidden && <span className="adm-tag danger">{t.hidden}</span>}
                <button type="button" className={`btn ghost small${r.hidden ? '' : ' danger'}`} onClick={() => toggle(r)}>{r.hidden ? t.show : t.hide}</button>
              </div>
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
