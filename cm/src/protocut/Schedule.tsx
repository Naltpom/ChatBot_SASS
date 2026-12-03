// Proto Cut : « Programmer les clips » — met d'un coup les clips créés d'une vidéo dans le planning de cm.
// Comptes choisis (un même espace), réglages de chaque réseau (mêmes panneaux que « Nouvelle publication », valables
// pour toute la série : la visibilité TikTok se choisit à la main), rythme (plage horaire, vidéos par jour, jour de
// départ, ordre) et ce qui est déjà prévu sur ces comptes (à la suite, ou compléter chaque jour). Aperçu modifiable,
// puis une publication par clip (envoi du MP4 par morceaux, comme le Composer), retenue dans le projet.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ALL, ApiError, PLATFORM_LABEL, createPost, creatorInfo, getAccounts, getPosts, putPart, submitPost, type Account,
} from '../api'
import { Avatar, Icon, Msg, Seg, Sheet } from '../components/ui'
import { COMPOSER_UI, type Opts } from '../composer/platforms'
import type { CreatorState } from '../composer/parts'
import { composerRules } from '../core/composer.ts'
import { buildBody, creatorInfoNeeded } from '../core/compose-flow.ts'
import { fmtDuration, fmtSize } from '../format'
import { t } from '../i18n'
import { useSession } from '../session'
import { errorText, useAdmin } from '../pages/admin/shared'
import * as api from './api'
import type { Clip, Job } from './api'
import { coverage, dayKey, planSeries, postText } from './logic'
import { partPlan } from '../core/upload-plan.ts'

const PREFS = 'pc.series'
const VIDEO_PLATFORMS = new Set(['tiktok', 'youtube', 'instagram', 'facebook'])
const keyOf = (a: Account) => `${a.platform}:${a.id}`
const nameOf = (a: Account) => a.name || (a.handle ? `@${a.handle}` : a.username ? `@${a.username}` : `${PLATFORM_LABEL[a.platform]} ${a.id}`)
const toMin = (v: string) => { const [h, m] = v.split(':').map(Number); return (h || 0) * 60 + (m || 0) }
const pad = (n: number) => String(n).padStart(2, '0')
const localInput = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
const fmtDay = (d: Date) => d.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' })
const fmtHour = (d: Date) => d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })

interface Prefs { from: string; to: string; perDay: number; order: 'score' | 'chrono'; mode: 'after' | 'fill'; picked: string[] }
const DEFAULT_PREFS: Prefs = { from: '07:00', to: '21:00', perDay: 5, order: 'score', mode: 'after', picked: [] }
function readPrefs(): Prefs { try { return { ...DEFAULT_PREFS, ...JSON.parse(localStorage.getItem(PREFS) || '{}') } } catch { return DEFAULT_PREFS } }

export default function ScheduleSheet({ job, clips, onClose, onJob }: { job: Job; clips: Clip[]; onClose: () => void; onJob: (j: Job) => void }) {
  const run = useAdmin()
  const { config } = useSession()
  const [prefs, setPrefs] = useState<Prefs>(readPrefs)
  useEffect(() => { try { localStorage.setItem(PREFS, JSON.stringify(prefs)) } catch { /* privé */ } }, [prefs])
  const set = (p: Partial<Prefs>) => setPrefs(x => ({ ...x, ...p }))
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
  useEffect(() => {
    for (const a of chosen) {
      const k = keyOf(a)
      if (!opts[k]) setOpts(o => ({ ...o, [k]: composerRules(a.platform).defaults(a) as Opts }))
      if (creatorInfoNeeded(a) && !creators[k]) {
        setCreators(c => ({ ...c, [k]: 'loading' }))
        creatorInfo(a.id).then(ci => setCreators(c => ({ ...c, [k]: ci }))).catch(e => setCreators(c => ({ ...c, [k]: { error: errorText(e) } })))
      }
    }
  }, [prefs.picked.join(','), accounts]) // eslint-disable-line react-hooks/exhaustive-deps
  // Ce qui est déjà prévu sur ces comptes (90 jours).
  useEffect(() => {
    if (!chosen.length) { setExisting({}); return }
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
  }, [prefs.picked.join(','), accounts]) // eslint-disable-line react-hooks/exhaustive-deps

  const ready = clips.filter(c => c.status === 'done')
  const pending = clips.filter(c => c.status !== 'done').length
  const ordered = useMemo(() => [...ready].sort((a, b) => prefs.order === 'score' ? (b.score ?? -1) - (a.score ?? -1) : a.start - b.start), [ready, prefs.order])
  const todo = ordered.filter(c => !skip.has(c.id))
  const lists = Object.values(existing)
  const from = toMin(prefs.from), to = toMin(prefs.to)
  const rangeOk = to - from >= 30
  const plan = useMemo(() => {
    if (!rangeOk) return []
    const [y, m, d] = startDay.split('-').map(Number)
    return planSeries(todo.length, { start: new Date(y, m - 1, d), from, to, perDay: prefs.perDay, mode: prefs.mode,
                                     existing: lists.length ? lists : [[]], notBefore: new Date(Date.now() + 20 * 60000) })
  }, [todo.length, startDay, from, to, prefs.perDay, prefs.mode, existing]) // eslint-disable-line react-hooks/exhaustive-deps
  const rows = todo.map((c, i) => ({ clip: c, at: moved[c.id] ? new Date(moved[c.id]) : plan[i] }))
  const startDate = useMemo(() => { const [y, m, d] = startDay.split('-').map(Number); return new Date(y, m - 1, d) }, [startDay])
  const cov = coverage(lists.length ? lists : [[]], prefs.perDay, startDate)
  const maxDur = Math.max(0, ...ready.map(c => c.end - c.start))

  const problems = chosen.flatMap(a => {
    const o = opts[keyOf(a)]
    if (!o) return []
    // Règles communes du Composer ; taille du clip inconnue avant l'envoi (une vidéo : pas de limite d'image).
    return composerRules(a.platform).problems(o, { creator: creators[keyOf(a)], duration: maxDur, config, kind: 'video', size: null,
      title: 'Clip', caption: '', fmtDuration, fmtSize }, t).map(p => `${nameOf(a)} : ${p}`)
  })
  const orgs = new Set(chosen.map(a => a.org_id ?? null))
  const blocked = !chosen.length || !rows.length || problems.length > 0 || orgs.size > 1 || !rangeOk || rows.some(r => !r.at)

  const send = async () => {
    setErr(''); setResult(null)
    const res = { ok: 0, dup: 0, fail: [] as string[] }
    setSending({ done: 0, total: rows.length, part: 0 })
    for (const [n, { clip, at }] of rows.entries()) {
      try {
        const r = await fetch(api.fileUrl(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
        if (!r.ok) throw new Error(`clip indisponible (${r.status})`)
        const blob = await r.blob()
        const slug = (clip.title || 'clip').replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').toLowerCase().slice(0, 60) || 'clip'
        // Le texte de chaque clip vaut pour tous les réseaux ; miniature choisie par le réseau (une image par vidéo).
        const own = Object.fromEntries(chosen.map(a => [keyOf(a), { ...opts[keyOf(a)], text: '', coverMs: null } as Opts]))
        const body = buildBody(org, { hasVideo: true, size: blob.size, duration: null, title: (clip.title || 'Clip').slice(0, 200),
          caption: postText(clip.caption || '', clip.hashtags || []), chosen, opts: own, creators: {}, when: 'at', at, sameTime: true, times: {} },
          { kind: 'file', name: `${slug}.mp4`, size: blob.size })
        const made = await createPost({ ...body, ref: `proto-cut/${job.id}/${clip.id}` })
        const parts = partPlan(blob.size, made.part_size || blob.size)
        for (const p of parts) {
          await putPart(made.post_id, p.index, blob.slice(p.start, p.start + p.length))
          setSending({ done: n, total: rows.length, part: (p.index + 1) / Math.max(parts.length, 1) })
        }
        await submitPost(made.post_id)
        onJob(await run(() => api.clipScheduled(job.id, clip.id, { post_id: made.post_id, at: at.toISOString(), accounts: chosen.map(a => `${PLATFORM_LABEL[a.platform]} ${nameOf(a)}`) })))
        res.ok++
      } catch (e) {
        if (e instanceof ApiError && e.status === 409 && e.data?.code === 'duplicate_ref') res.dup++
        else res.fail.push(`${clip.title || clip.id} : ${errorText(e)}`)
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
    <Sheet title="Programmer les clips" onClose={sending ? () => {} : onClose} className="pc-sheet pc-series">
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
          {!rangeOk && <span className="tiny field-err">La plage horaire doit durer au moins 30 minutes.</span>}
          <div className="field">Ordre
            <Seg label="Ordre" value={prefs.order} options={[['score', 'Meilleures notes d’abord'], ['chrono', 'Ordre de la vidéo']]} onChange={order => set({ order })} />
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
              const P = COMPOSER_UI[a.platform].journey?.Panel || COMPOSER_UI[a.platform].Panel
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
                    <span className="tiny muted">{Math.round(clip.end - clip.start)} s{clip.score != null ? ` · note ${clip.score}` : ''}{clip.scheduled ? ` · déjà programmé le ${fmtDay(new Date(clip.scheduled.at))}` : ''}</span>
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
            {rows[0]?.at && <span className="tiny muted">Du {fmtDay(rows[0].at)} {fmtHour(rows[0].at)} au {fmtDay(rows[rows.length - 1].at!)} {fmtHour(rows[rows.length - 1].at!)} · heures de votre appareil.</span>}
          </section>
        )}

        {orgs.size > 1 && <Msg kind="err">Ces comptes sont dans des espaces différents : choisissez des comptes d’un même espace.</Msg>}
        {problems.map(p => <span key={p} className="tiny field-err">{p}</span>)}
        {chosen.map(a => a.platform).filter((p, i, l) => l.indexOf(p) === i).map(p => {
          const l = COMPOSER_UI[p].legal, rules = composerRules(p)
          return l ? <p key={p} className="tiny muted" style={{ margin: 0 }}><l.Note branded={chosen.some(a => a.platform === p && !!rules.branded?.(opts[keyOf(a)]))} /></p> : null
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
