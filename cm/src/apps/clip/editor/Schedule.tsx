// Proto Cut : « Programmer les clips » — met d'un coup les clips créés d'une vidéo dans le planning de cm.
// Comptes choisis (un même espace), réglages de chaque réseau (mêmes panneaux que « Nouvelle publication », valables
// pour toute la série : la visibilité TikTok se choisit à la main), rythme (plage horaire, vidéos par jour, jour de
// départ, ordre) et ce qui est déjà prévu sur ces comptes (à la suite, ou compléter chaque jour). Aperçu modifiable,
// puis une publication par clip (envoi du MP4 par morceaux, comme le Composer), retenue dans le projet.
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ALL, ApiError, PLATFORM_LABEL, createPost, creatorInfo, getAccounts, getPosts, putPart, submitPost, type Account,
} from '../../../api.ts'
import { Avatar, Icon, Msg, Seg, Sheet } from '../../../ui/ui'
import { COMPOSER, type Opts } from '../../content/composer/platforms'
import type { CreatorState } from '../../content/composer/parts'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { errorText, useAdmin } from '../../../pages/admin/shared'
import { askRotation } from '../../../components/Storage'
import { t } from '../../../lib/i18n'
import { isRotationCancelled } from '../../../core/socle/storage.ts'
import * as api from '../api'
import type { Clip, Job } from '../api'
import { coverage, dayKey, planSeries, postText } from '../../../core/apps/clip/jobs/clip.ts'
import {
  SERIES_MIN_RANGE_MIN, SERIES_PROBLEM, clipFileName, localInput, notBefore, orderClips, parseSeriesPrefs, postRef, scheduleHint, seriesProblems,
  toMin, type SeriesPrefs,
} from '../../../core/apps/clip/jobs/clip-jobs.ts'

const PREFS = 'pc.series'
const VIDEO_PLATFORMS = new Set(['tiktok', 'youtube', 'instagram', 'facebook'])
const keyOf = (a: Account) => `${a.platform}:${a.id}`
const nameOf = (a: Account) => a.name || (a.handle ? `@${a.handle}` : a.username ? `@${a.username}` : `${PLATFORM_LABEL[a.platform]} ${a.id}`)
const fmtDay = (d: Date) => d.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' })
const fmtHour = (d: Date) => d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
const hintText = (clip: Clip) => {
  const h = scheduleHint(clip.publication)
  return h ? h.text.replace('{day}', h.at ? fmtDay(new Date(h.at)) : '') : ''
}

function readPrefs(): SeriesPrefs { try { return parseSeriesPrefs(localStorage.getItem(PREFS)) } catch { return parseSeriesPrefs(null) } }

export default function ScheduleSheet({ job, clips, onClose, onJob }: { job: Job; clips: Clip[]; onClose: () => void; onJob: (j: Job) => void }) {
  const run = useAdmin()
  const { config } = useSession()
  const [prefs, setPrefs] = useState<SeriesPrefs>(readPrefs)
  useEffect(() => { try { localStorage.setItem(PREFS, JSON.stringify(prefs)) } catch { /* privé */ } }, [prefs])
  const set = (p: Partial<SeriesPrefs>) => setPrefs(x => ({ ...x, ...p }))
  const tomorrow = useMemo(() => { const d = new Date(); d.setDate(d.getDate() + 1); return dayKey(d) }, [])
  const [startDay, setStartDay] = useState(tomorrow)

  const [accounts, setAccounts] = useState<Account[] | null>(null)
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  const [creators, setCreators] = useState<Record<string, CreatorState>>({})
  const [existing, setExisting] = useState<Record<string, Date[]>>({})
  const [err, setErr] = useState('')
  const [skip, setSkip] = useState<Set<string>>(new Set())
  const [moved, setMoved] = useState<Record<string, string>>({})
  const [sending, setSending] = useState<{ done: number; total: number; part: number } | null>(null)
  const [result, setResult] = useState<{ ok: number; dup: number; fail: string[] } | null>(null)

  useEffect(() => {
    run(() => getAccounts(ALL)).then(list => setAccounts(list.filter(a => VIDEO_PLATFORMS.has(a.platform) && a.can_publish && !a.needs_reconnect)))
      .catch(e => setErr(errorText(e)))
  }, [run])
  const chosen = (accounts || []).filter(a => prefs.picked.includes(keyOf(a)))
  const org = chosen[0]?.org_id ?? null
  const toggle = (a: Account) => {
    const k = keyOf(a)
    if (prefs.picked.includes(k)) { set({ picked: prefs.picked.filter(x => x !== k) }); return }
    set({ picked: [...prefs.picked, k] })
  }
  // Réglages par compte (défauts du Composer) et options du créateur TikTok.
  const unset = chosen.filter(a => !opts[keyOf(a)])
  if (unset.length) setOpts(o => { const n = { ...o }; for (const a of unset) n[keyOf(a)] = COMPOSER[a.platform].defaults(a); return n })
  const unread = chosen.filter(a => COMPOSER[a.platform].needsCreatorInfo && !creators[keyOf(a)])
  if (unread.length) setCreators(c => { const n = { ...c }; for (const a of unread) n[keyOf(a)] = 'loading'; return n })
  const asked = useRef(new Set<string>())
  useEffect(() => {
    for (const a of accounts || []) {
      const k = keyOf(a)
      if (creators[k] !== 'loading' || asked.current.has(k)) continue
      asked.current.add(k)
      creatorInfo(a.id).then(ci => setCreators(c => ({ ...c, [k]: ci }))).catch(e => setCreators(c => ({ ...c, [k]: { error: errorText(e) } })))
    }
  }, [creators, accounts])
  // Ce qui est déjà prévu sur ces comptes (90 jours).
  const pickedChanged = useChanged(prefs.picked.join(','), accounts)
  if (pickedChanged && !chosen.length) setExisting({})
  useEffect(() => {
    if (!chosen.length) return
    const from = new Date(); from.setHours(0, 0, 0, 0)
    const to = new Date(from); to.setDate(to.getDate() + 90)
    run(() => getPosts(ALL, from, to, { status: 'upcoming', limit: 500 })).then(posts => {
      const by: Record<string, Date[]> = {}
      for (const a of chosen) by[keyOf(a)] = []
      for (const p of posts) for (const tg of p.targets) {
        const k = `${tg.platform}:${tg.account_id}`
        if (by[k] && tg.scheduled_at) by[k].push(new Date(tg.scheduled_at))
      }
      setExisting(by)
    }).catch(() => setExisting({}))
  }, [prefs.picked.join(','), accounts]) // eslint-disable-line react-hooks/exhaustive-deps -- chosen suit prefs.picked (comparé par valeur) et accounts ; run, l'enveloppe des appels d'administration, est lu à ce moment

  const ready = clips.filter(c => c.status === 'done')
  const pending = clips.filter(c => c.status !== 'done').length
  const ordered = useMemo(() => orderClips(ready, prefs.order), [ready, prefs.order])
  const todo = ordered.filter(c => !skip.has(c.id))
  const lists = Object.values(existing)
  const from = toMin(prefs.from), to = toMin(prefs.to)
  const plan = useMemo(() => {
    if (to - from < SERIES_MIN_RANGE_MIN) return []
    const [y, m, d] = startDay.split('-').map(Number)
    return planSeries(todo.length, { start: new Date(y, m - 1, d), from, to, perDay: prefs.perDay, mode: prefs.mode,
                                     existing: lists.length ? lists : [[]], notBefore: notBefore(new Date()) })
  }, [todo.length, startDay, from, to, prefs.perDay, prefs.mode, existing]) // eslint-disable-line react-hooks/exhaustive-deps -- lists dérive de existing, déjà dans le tableau
  const rows = todo.map((c, i) => ({ clip: c, at: moved[c.id] ? new Date(moved[c.id]) : plan[i] }))
  const lastRow = rows.at(-1)
  const startDate = useMemo(() => { const [y, m, d] = startDay.split('-').map(Number); return new Date(y, m - 1, d) }, [startDay])
  const cov = coverage(lists.length ? lists : [[]], prefs.perDay, startDate)
  const maxDur = Math.max(0, ...ready.map(c => c.end - c.start))

  const problems = chosen.flatMap(a => {
    const o = opts[keyOf(a)]
    if (!o) return []
    return COMPOSER[a.platform].problems(o, { ci: creators[keyOf(a)], duration: maxDur, config, kind: 'video',
      file: new File([], 'clip.mp4', { type: 'video/mp4' }), title: 'Clip', caption: '' }).map(p => `${nameOf(a)} : ${p}`)
  })
  const series = seriesProblems({ chosenOrgs: chosen.map(a => a.org_id), rows, from, to })
  const blocked = series.length > 0 || problems.length > 0

  const send = async () => {
    setErr(''); setResult(null)
    const res = { ok: 0, dup: 0, fail: [] as string[] }
    setSending({ done: 0, total: rows.length, part: 0 })
    for (const [n, { clip, at }] of rows.entries()) {
      try {
        const r = await fetch(api.fileUrl(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
        if (!r.ok) throw new Error(`clip indisponible (${r.status})`)
        const blob = await r.blob()
        const targets = chosen.map(a => {
          // Le texte de chaque clip vaut pour tous les réseaux ; miniature choisie par le réseau (une image par vidéo).
          const o = { ...opts[keyOf(a)], text: '', coverMs: null } as Opts
          return { platform: a.platform, account_id: a.id, scheduled_at: at.toISOString(), options: COMPOSER[a.platform].toApi(o, false, 'video') }
        })
        const made = await createPost({ org_id: org, title: (clip.title || 'Clip').slice(0, 200), caption: postText(clip.caption || '', clip.hashtags || []),
                                        file_name: `${clipFileName(clip.title)}.mp4`, video_size: blob.size, ref: postRef(job.id, clip.id), targets }, askRotation)
        const parts = made.part_count || 0, size = made.part_size || blob.size
        for (let i = 0; i < parts; i++) {
          await putPart(made.post_id, i, blob.slice(i * size, Math.min(blob.size, (i + 1) * size)))
          setSending({ done: n, total: rows.length, part: (i + 1) / Math.max(parts, 1) })
        }
        await submitPost(made.post_id)
        onJob(await run(() => api.clipScheduled(job.id, clip.id, { post_id: made.post_id, at: at.toISOString(), accounts: chosen.map(a => `${PLATFORM_LABEL[a.platform]} ${nameOf(a)}`) })))
        res.ok++
      } catch (e) {
        if (e instanceof ApiError && e.status === 409 && e.data?.code === 'duplicate_ref') res.dup++
        else res.fail.push(`${clip.title || clip.id} : ${isRotationCancelled(e) ? t('Non envoyé : la place n’a pas été libérée.') : errorText(e)}`)
      }
      setSending({ done: n + 1, total: rows.length, part: 0 })
    }
    setSending(null); setResult(res)
  }

  if (result) {
    return (
      <Sheet title="Clips programmés" onClose={onClose} className="pc-sheet">
        <div className="col" style={{ gap: 12 }}>
          {result.ok > 0 && <Msg kind="ok">{result.ok} clip{result.ok > 1 ? 's' : ''} programmé{result.ok > 1 ? 's' : ''} dans le planning.</Msg>}
          {result.dup > 0 && <Msg kind="info">{result.dup} clip{result.dup > 1 ? 's étaient' : ' était'} déjà programmé{result.dup > 1 ? 's' : ''} : rien n’a été doublé.</Msg>}
          {result.fail.map(f => <Msg key={f} kind="err">{f}</Msg>)}
          <Link className="btn btn-primary btn-block btn-lg" to="/planning"><Icon name="calendar" />Voir le planning</Link>
          <button type="button" className="btn btn-block" onClick={onClose}>Fermer</button>
        </div>
      </Sheet>
    )
  }

  return (
    <Sheet title="Programmer les clips" locked={!!sending} onClose={sending ? () => {} : onClose} className="pc-sheet pc-series">
      <div className="col" style={{ gap: 16 }}>
        <span className="small muted">{ready.length} clip{ready.length > 1 ? 's' : ''} créé{ready.length > 1 ? 's' : ''}{pending ? ` · ${pending} pas encore créé${pending > 1 ? 's' : ''} (validez-les pour les programmer)` : ''}. Chaque clip devient une publication du planning, avec son titre, sa légende et ses hashtags.</span>

        <section className="col" style={{ gap: 8 }}>
          <span className="pc-label">Comptes</span>
          {!accounts && <span className="tiny muted">Lecture des comptes…</span>}
          {accounts && !accounts.length && <Msg kind="info">Aucun compte vidéo connecté : connectez TikTok, YouTube ou Instagram dans « Comptes ».</Msg>}
          <div className="pc-accs">
            {(accounts || []).map(a => {
              const k = keyOf(a), on = prefs.picked.includes(k)
              const other = !on && chosen.length > 0 && (a.org_id ?? null) !== org
              return (
                <button key={k} type="button" className="pc-acc" aria-pressed={on} disabled={other || !!sending} onClick={() => toggle(a)}
                        title={other ? 'Autre espace : une publication appartient à un seul espace' : undefined}>
                  <Avatar src={a.avatar_url} name={nameOf(a)} platform={a.platform} size="sm" />
                  <span className="col" style={{ minWidth: 0 }}><b className="small pc-ellipsis">{nameOf(a)}</b><span className="tiny muted">{PLATFORM_LABEL[a.platform]}{a.owner && !a.mine ? ` · ${a.owner}` : ''}</span></span>
                  {on && <Icon name="check" size={16} />}
                </button>
              )
            })}
          </div>
        </section>

        <section className="col" style={{ gap: 10 }}>
          <span className="pc-label">Rythme</span>
          <div className="pc-rhythm">
            <label className="field">De<input className="input" type="time" value={prefs.from} onChange={e => set({ from: e.target.value })} /></label>
            <label className="field">À<input className="input" type="time" value={prefs.to} onChange={e => set({ to: e.target.value })} /></label>
            <label className="field">À partir du<input className="input" type="date" min={dayKey(new Date())} value={startDay} onChange={e => setStartDay(e.target.value || tomorrow)} /></label>
            <label className="field">Vidéos par jour
              <input className="input" type="number" min={1} max={24} value={prefs.perDay} onChange={e => set({ perDay: Math.max(1, Math.min(24, Number(e.target.value) || 1)) })} />
            </label>
          </div>
          {series.includes(SERIES_PROBLEM.range) && <span className="tiny field-err">{SERIES_PROBLEM.range}</span>}
          <div className="field">Ordre
            <Seg label="Ordre" value={prefs.order} options={[['score', 'Meilleures notes d’abord'], ['video', 'Ordre de la vidéo']]} onChange={order => set({ order })} />
          </div>
          {chosen.length > 0 && (
            <div className="pc-cov">
              <Icon name="calendar" size={16} />
              <span className="small">{cov.total === 0 ? 'Rien n’est encore prévu sur ces comptes.'
                : <>Déjà prévu à partir du {fmtDay(startDate)} : <b>{cov.total}</b> publication{cov.total > 1 ? 's' : ''}{cov.last ? <>, jusqu’au <b>{fmtDay(cov.last)}</b></> : null}
                  {cov.fullUntil ? <> ; au moins <b>{prefs.perDay} par jour</b> jusqu’au <b>{fmtDay(cov.fullUntil)}</b></> : <> ; aucun jour n’a encore {prefs.perDay} vidéos</>}.</>}</span>
            </div>
          )}
          {chosen.length > 0 && cov.total > 0 && (
            <Seg label="Avec ce qui est déjà prévu" value={prefs.mode} onChange={mode => set({ mode })}
                 options={[['after', 'À la suite'], ['fill', `Compléter jusqu’à ${prefs.perDay}/jour`]]} />
          )}
        </section>

        {chosen.length > 0 && (
          <section className="col" style={{ gap: 10 }}>
            <span className="pc-label">Réglages par réseau (pour toute la série)</span>
            <span className="tiny muted">Titre, légende et hashtags : ceux de chaque clip.</span>
            {chosen.map(a => {
              const k = keyOf(a), o = opts[k]
              if (!o) return null
              const P = COMPOSER[a.platform].journey?.Panel || COMPOSER[a.platform].Panel
              return (
                <div key={k} className="card col pc-series-panel" style={{ gap: 8 }}>
                  <b className="small">{PLATFORM_LABEL[a.platform]} · {nameOf(a)}</b>
                  <P account={a} o={o as never} busy={!!sending} set={(p: Partial<Opts>) => setOpts(x => ({ ...x, [k]: { ...x[k], ...p } as Opts }))}
                     common={{ title: ordered[0]?.title || 'Clip', caption: '' }} media={{ src: null, duration: maxDur }} ci={creators[k]}
                     kind="video" config={config} duration={maxDur} mainCaption="" image={{ url: null, fromDrive: false, pick: () => {} }} />
                </div>
              )
            })}
          </section>
        )}

        {chosen.length > 0 && rows.length > 0 && (
          <section className="col" style={{ gap: 8 }}>
            <span className="pc-label">Aperçu ({rows.length} publication{rows.length > 1 ? 's' : ''})</span>
            <ol className="pc-plan">
              {rows.map(({ clip, at }) => (
                <li key={clip.id}>
                  <span className="col" style={{ minWidth: 0, flex: 1 }}>
                    <b className="small pc-ellipsis">{clip.title || 'Clip'}</b>
                    <span className="tiny muted">{Math.round(clip.end - clip.start)} s{clip.score != null ? ` · note ${clip.score}` : ''}{hintText(clip) && ` · ${hintText(clip)}`}</span>
                  </span>
                  {at
                    ? <input className="input pc-plan-at" type="datetime-local" value={localInput(at)} disabled={!!sending}
                             onChange={e => setMoved(m => ({ ...m, [clip.id]: e.target.value }))} aria-label={`Heure de « ${clip.title} »`} />
                    : <span className="tiny field-err">pas de créneau</span>}
                  <button type="button" className="btn btn-sm btn-ghost icon-btn" disabled={!!sending} onClick={() => setSkip(s => new Set(s).add(clip.id))} aria-label="Ne pas programmer ce clip"><Icon name="close" size={15} /></button>
                </li>
              ))}
            </ol>
            {skip.size > 0 && <button type="button" className="linkbtn tiny" style={{ alignSelf: 'flex-start' }} onClick={() => setSkip(new Set())}>Remettre les {skip.size} clip{skip.size > 1 ? 's' : ''} retirés</button>}
            {rows[0]?.at && lastRow && <span className="tiny muted">Du {fmtDay(rows[0].at)} {fmtHour(rows[0].at)} au {fmtDay(lastRow.at)} {fmtHour(lastRow.at)} · heures de votre appareil.</span>}
          </section>
        )}

        {series.includes(SERIES_PROBLEM.spaces) && <Msg kind="err">{SERIES_PROBLEM.spaces}</Msg>}
        {problems.map(p => <span key={p} className="tiny field-err">{p}</span>)}
        {chosen.map(a => a.platform).filter((p, i, l) => l.indexOf(p) === i).map(p => {
          const l = COMPOSER[p].legal
          return l ? <p key={p} className="tiny muted" style={{ margin: 0 }}><l.Note branded={chosen.some(a => a.platform === p && l.branded(opts[keyOf(a)]))} /></p> : null
        })}
        {err && <Msg kind="err">{err}</Msg>}
        {sending && (
          <div className="col" style={{ gap: 6 }}>
            <span className="small">Envoi du clip {Math.min(sending.done + 1, sending.total)} / {sending.total}…</span>
            <span className="pc-bar"><i style={{ width: `${((sending.done + sending.part) / sending.total) * 100}%` }} /></span>
          </div>
        )}
        <button type="button" className="btn btn-primary btn-block btn-lg" disabled={blocked || !!sending} onClick={send}>
          <Icon name="calendar" />{sending ? 'Programmation…' : `Programmer ${rows.length} clip${rows.length > 1 ? 's' : ''}`}
        </button>
        {ready.length === 0 && <span className="tiny muted">Aucun clip créé pour l’instant : validez des clips dans le studio.</span>}
      </div>
    </Sheet>
  )
}
