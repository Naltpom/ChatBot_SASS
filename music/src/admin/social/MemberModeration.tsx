// Page de modération d'un membre : ce qu'il a publié dans l'app Ghost Hands et ceux de ses messages privés qui ont été
// signalés, avec de quoi masquer chaque contenu.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useI18n } from '../../i18n'
import { errText, Retry, Stat, useAdmin } from '../shared'
import { getMemberModeration, hideOfMember, type MemberModeration as Data, type ReportKind } from './api'
import { socialText } from './text'

export default function MemberModeration({ id }: { id: number }) {
  const { t, run, day } = useAdmin()
  const s = socialText(useI18n().lang)
  const [d, setD] = useState<Data | null>(null)
  const [err, setErr] = useState('')
  const [msg, setMsg] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let alive = true
    setErr('')
    run(() => getMemberModeration(id)).then(x => { if (alive) setD(x) }, e => { if (alive) setErr(errText(e, t)) })
    return () => { alive = false }
  }, [id, reload]) // eslint-disable-line react-hooks/exhaustive-deps

  const hide = async (kind: ReportKind, targetId: number) => {
    setMsg('')
    try {
      await run(() => hideOfMember(id, kind, targetId))
      setReload(n => n + 1)
    } catch (e) { setMsg(errText(e, t)) }
  }

  const action = (hidden: boolean, kind: ReportKind, targetId: number) => (hidden
    ? <div className="adm-tags"><span className="adm-tag danger">{s.modHidden}</span></div>
    : <div className="adm-actions"><button type="button" className="btn ghost small danger" onClick={() => hide(kind, targetId)}>{s.modHide}</button></div>)

  const back = <p><Link to="/admin/members">← {s.modBack}</Link></p>
  if (err && !d) return <>{back}<Retry text={err} onRetry={() => setReload(n => n + 1)} /></>
  if (!d) return <>{back}<p className="empty">{t.loading}</p></>
  const c = d.counts
  const p = d.profile

  return (
    <>
      {back}
      {!p ? <p className="muted">{s.modNoProfile}</p> : (
        <div className="adm-row mod-who">
          <div>
            <b>@{p.handle}</b> {p.display_name}
            {p.bio && <small className="adm-sub muted">{p.bio}</small>}
          </div>
          {p.hidden && <div className="adm-tags"><span className="adm-tag danger">{s.modProfileHidden}</span></div>}
          {!p.hidden && action(false, 'profile', id)}
        </div>
      )}
      {msg && <div className="msg err" role="alert">{msg}</div>}

      <div className="adm-stats">
        <Stat label={s.modPosts} value={c.posts} />
        <Stat label={s.modComments} value={c.comments} />
        <Stat label={s.modSent} value={c.messages} />
        <Stat label={s.modFriends} value={c.friends} />
        <Stat label={s.modBlockedBy} value={c.blocked_by} />
        <Stat label={s.modReports} value={c.reports} sub={`${s.modReportsSub(c.reports_open)} · ${s.modReportsMade(c.reports_made)}`} />
      </div>
      {c.reports_open > 0 && <p><Link to="/admin/reports">{s.modReportsSub(c.reports_open)} →</Link></p>}

      <section className="mod-section">
        <h2>{s.modMessages}</h2>
        <p className="muted">{s.modMessagesHint}</p>
        {d.messages.length === 0 ? <p className="empty">{s.modNone}</p> : (
          <ul className="adm-list">
            {d.messages.map(m => (
              <li key={m.id} className="adm-row">
                <div><q>{m.body}</q><small className="adm-sub muted">{s.modTo(m.to)} · {day(m.created_at)} · {s.modReported(m.reports)}</small></div>
                {action(m.hidden, 'message', m.id)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mod-section">
        <h2>{s.modComments} <small className="muted">{c.comments > d.comments.length ? s.modLatest : ''}</small></h2>
        {d.comments.length === 0 ? <p className="empty">{s.modNone}</p> : (
          <ul className="adm-list">
            {d.comments.map(m => (
              <li key={m.id} className="adm-row">
                <div><q>{m.body}</q><small className="adm-sub muted">{s.modOnPost(m.post.title)} · {day(m.created_at)}</small></div>
                {action(m.hidden, 'comment', m.id)}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mod-section">
        <h2>{s.modPosts} <small className="muted">{c.posts > d.posts.length ? s.modLatest : ''}</small></h2>
        {d.posts.length === 0 ? <p className="empty">{s.modNone}</p> : (
          <ul className="adm-list">
            {d.posts.map(m => (
              <li key={m.id} className="adm-row">
                <div><b>{m.title}</b> <small className="muted">({m.credit_name})</small>
                  <small className="adm-sub muted">{s.modVotes(m.votes)} · {day(m.created_at)}</small></div>
                {action(m.hidden, 'post', m.id)}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}
