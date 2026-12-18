// File de vérification : chaque partage est en ligne tout de suite ; l'admin le regarde (image, partition, écoute)
// sous 24 h. Un partage modifié revient avec ce qui a été vu la dernière fois.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useI18n } from '../../i18n'
import { GrooveGrid } from '../../components/Groove'
import { playGrid } from '../../drumSynth'
import { Chips, errText, ListState, useAdmin, usePaged } from '../shared'
import { getChecks, imageUrl, MOTIVES_BY_KIND, postCheck, type CheckGrid, type CheckItem, type Motive } from './api'
import { socialText } from './text'

type Hide = { id: number; what: 'hide_post' | 'hide_image'; motive: Motive }

function Cover({ name, alt }: { name: string | null; alt: string }) {
  const { lang } = useI18n()
  const s = socialText(lang)
  return name ? <img className="chk-img" src={imageUrl(name)} alt={alt} loading="lazy" /> : <span className="chk-img none">{s.chkNoImage}</span>
}

function Version({ g, label }: { g: CheckGrid; label: string }) {
  return (
    <div className="chk-version">
      <Cover name={g.image} alt={label} />
      <GrooveGrid g={g} label={label} />
    </div>
  )
}

export default function Checks() {
  const { t, run, day } = useAdmin()
  const s = socialText(useI18n().lang)
  const [msg, setMsg] = useState('')
  const [done, setDone] = useState<Set<number>>(new Set())
  const [hide, setHide] = useState<Hide | null>(null)
  const [playing, setPlaying] = useState<number | null>(null)
  const stopRef = useRef<(() => void) | null>(null)
  const list = usePaged(getChecks, 'checks')

  useEffect(() => () => stopRef.current?.(), [])

  const listen = (c: CheckItem) => {
    stopRef.current?.()
    stopRef.current = null
    if (playing === c.id) { setPlaying(null); return }
    setPlaying(c.id)
    stopRef.current = playGrid(c.current, () => { setPlaying(p => (p === c.id ? null : p)); stopRef.current = null })
  }

  const act = async (c: CheckItem, action: 'ok' | 'hide_post' | 'hide_image', motive?: Motive) => {
    setMsg('')
    try {
      await run(() => postCheck(c.id, action, motive))
      setDone(d => new Set(d).add(c.id)); setHide(null)
    } catch (e) { setMsg(errText(e, t)) }
  }

  const what = (c: CheckItem) => (!c.changed ? s.chkNew : [c.changed.notes && s.chkNotesChanged, c.changed.image && s.chkImageChanged].filter(Boolean).join(' · '))

  return (
    <>
      <p className="muted">{s.chkHint}</p>
      {msg && <div className="msg err" role="alert">{msg}</div>}
      <ListState list={list} empty={s.chkEmpty}>{items => (
        <ul className="adm-list">
          {items.filter(c => !done.has(c.id)).map(c => (
            <li key={c.id} className="adm-row chk-row">
              <div>
                <b>{c.current.title}</b> <small className="muted">({c.credit_name})</small>
                <small className="adm-sub muted">
                  <Link to={`/admin/members/${c.user_id}`}>@{c.author ?? '?'}</Link> · {s.chkSince(day(c.since))}
                  {c.checked_at && ` · ${s.chkLastCheck(day(c.checked_at))}`} · {s.modVotes(c.votes)} · {s.chkComments(c.comments)}
                </small>
              </div>
              <div className="adm-tags">
                <span className={`adm-tag${c.changed ? ' admin' : ''}`}>{what(c)}</span>
                {c.late && <span className="adm-tag danger">{s.chkLate}</span>}
              </div>
              <div className="chk-versions">
                <Version g={c.current} label={s.chkNow(c.current.title)} />
                {c.previous && (
                  <details>
                    <summary>{s.chkBefore}</summary>
                    <Version g={c.previous} label={s.chkThen(c.previous.title)} />
                  </details>
                )}
              </div>
              {hide?.id === c.id ? (
                <div className="adm-actions chk-hide">
                  <Chips value={hide.motive} onChange={m => setHide({ ...hide, motive: m })}
                         options={MOTIVES_BY_KIND[hide.what === 'hide_post' ? 'post' : 'image'].map(m => [m, s.repMotive[m]] as [Motive, string])} />
                  <button type="button" className="btn small danger" onClick={() => act(c, hide.what, hide.motive)}>
                    {hide.what === 'hide_post' ? s.chkHidePost : s.chkHideImage}
                  </button>
                  <button type="button" className="btn ghost small" onClick={() => setHide(null)}>{t.cancel}</button>
                </div>
              ) : (
                <div className="adm-actions">
                  <button type="button" className="btn ghost small" aria-pressed={playing === c.id} onClick={() => listen(c)}>
                    {playing === c.id ? t.subStop : t.subListen}
                  </button>
                  <button type="button" className="btn small" onClick={() => act(c, 'ok')}>{s.chkOk}</button>
                  {c.current.image && <button type="button" className="btn ghost small danger"
                    onClick={() => setHide({ id: c.id, what: 'hide_image', motive: 'sexual' })}>{s.chkHideImage}</button>}
                  <button type="button" className="btn ghost small danger"
                    onClick={() => setHide({ id: c.id, what: 'hide_post', motive: 'sexual' })}>{s.chkHidePost}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}</ListState>
    </>
  )
}
