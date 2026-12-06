// Clip Maker → Nouveau, « Twitch » : clips de la chaîne faits par tout le monde et streams de la personne ; projet
// depuis 1 à 10 clips ou depuis un passage d'un stream. Règles dans core/clip-twitch.ts ; la connexion se fait dans
// Réglages (TwitchSection.tsx), ou ici pour qui n'a pas les Réglages.
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ApiError, getTwitchAccounts, startTwitchOAuth } from '../api'
import { Icon, Msg, Sheet, Skeleton } from '../components/ui'
import { Pill, toneColor, useAdmin } from '../pages/admin/shared'
import { locale, t } from '../i18n'
import { APPS } from '../core/apps.ts'
import { fmtCount, fmtTime, type LaunchSettings, type Options } from '../core/clip.ts'
import { launchMode, launchOptions, optionsOf } from '../core/clip-jobs.ts'
import { CLIP_ERROR, canLaunch, claudeReady, clipErrorCode, quotaLines, sourceTooLong, type QuotaLine } from '../core/clip-access.ts'
import { TWITCH_ERROR_LABEL, isTwitchAuthorizeUrl, twitchName, type TwitchAccount, type TwitchAccounts } from '../core/twitch.ts'
import {
  TWITCH_CLIPS_FULL, TWITCH_CLIPS_MAX, TWITCH_DEFAULT_PERIOD, TWITCH_PERIODS, TWITCH_TYPE_LABEL, canCheckClip, checkPassage, clipTwitchErrorLabel,
  copyView, defaultPassage, expiryLine, fmtClock, launchTitle, pickTwitchAccount, refusedLine, toggleClip, videoExpiry, videoUsable,
  type TwitchClip, type TwitchClipJobs, type TwitchLaunch, type TwitchPage, type TwitchPeriod, type TwitchVideo,
} from '../core/clip-twitch.ts'
import * as api from './api'
import { OptionsForm, useAutoSchedule } from './parts'

const CLIP_ROOT = APPS.clip.siteHome
const TAP_TARGET = { minHeight: 44 }

const errorText = (e: unknown): string => {
  const label = clipTwitchErrorLabel(e)
  return label ? t(label) : (e as Error)?.message || t('Erreur')
}
const fmtDate = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: 'numeric' }) : '')

export default function Twitch({ settings, admin }: { settings: LaunchSettings | null; admin: boolean }) {
  const [data, setData] = useState<TwitchAccounts | null>(null)
  const [loadErr, setLoadErr] = useState('')
  const [chosen, setChosen] = useState<number | null>(null)
  const [view, setView] = useState<'clips' | 'videos'>('clips')
  const [launch, setLaunch] = useState<TwitchLaunch | null>(null)
  useEffect(() => {
    getTwitchAccounts().then(d => { setData(d); setLoadErr('') }).catch(e => setLoadErr(errorText(e)))
  }, [])
  if (data && !data.enabled) return null
  const id = data ? pickTwitchAccount(data.accounts, chosen) : null
  const account = data?.accounts.find(a => a.id === id) ?? null
  return (
    <section className="card col" aria-labelledby="pc-twitch-new" style={{ gap: 12, minWidth: 0 }}>
      <h2 id="pc-twitch-new" className="pc-h2">{t('Twitch')}</h2>
      {loadErr && <Msg kind="err">{loadErr}</Msg>}
      {!data && !loadErr && <Skeleton h={56} />}
      {data && !account && <Connect admin={admin} />}
      {data && account && (
        <>
          {data.accounts.length > 1 && (
            <label className="field">{t('Chaîne')}
              <select className="select" value={account.id} onChange={e => setChosen(Number(e.target.value))}>
                {data.accounts.map(a => <option key={a.id} value={a.id}>{twitchName(a)}</option>)}
              </select>
            </label>
          )}
          {account.status !== 'ok' && <Msg kind="err">{t(TWITCH_ERROR_LABEL.twitch_reconnect)}</Msg>}
          <div className="pc-themes" role="group" aria-label={t('Contenus Twitch')}>
            {([['clips', t('Clips')], ['videos', t('Streams')]] as const).map(([k, label]) => (
              <button key={k} type="button" className="chip" style={TAP_TARGET} aria-pressed={view === k} onClick={() => setView(k)}>{label}</button>
            ))}
          </div>
          {view === 'clips'
            ? <ClipsList key={account.id} account={account} onLaunch={clips => setLaunch({ kind: 'clips', account_id: account.id, clips })} />
            : <VideosList key={account.id} account={account} maxMin={settings?.max_source_min ?? null}
                          onLaunch={(video, start, end) => setLaunch({ kind: 'vod', account_id: account.id, video, start, end })} />}
        </>
      )}
      {launch && <LaunchSheet launch={launch} onClose={() => setLaunch(null)} />}
    </section>
  )
}

/** Sans chaîne : les Réglages pour un admin de CM, sinon la connexion directe (retour sur Clip Maker). */
function Connect({ admin }: { admin: boolean }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const connect = async () => {
    setBusy(true); setErr('')
    try {
      const { authorize_url } = await startTwitchOAuth()
      if (!isTwitchAuthorizeUrl(authorize_url)) throw new Error(t('Adresse de connexion Twitch inattendue.'))
      window.location.assign(authorize_url)
    } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      <span className="small muted">{t('Connectez votre chaîne Twitch pour faire des clips verticaux de ses clips et de vos streams.')}</span>
      {err && <Msg kind="err">{err}</Msg>}
      {admin
        ? <Link className="btn btn-primary" style={{ alignSelf: 'flex-start' }} to={`${CLIP_ROOT}?onglet=reglages`}>{t('Connecter Twitch')}</Link>
        : <button type="button" className="btn btn-primary" style={{ alignSelf: 'flex-start' }} onClick={connect} disabled={busy}>
            {busy ? t('Ouverture de Twitch…') : t('Connecter Twitch')}
          </button>}
    </div>
  )
}

/** Liste paginée : première page à l'ouverture, suivantes par `more`. `fetch` doit rester stable. */
function usePages<T>(fetch: (after: string | null) => Promise<TwitchPage<T>>) {
  const run = useAdmin()
  const [page, setPage] = useState<TwitchPage<T> | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    let off = false
    run(() => fetch(null)).then(p => { if (!off) setPage(p) }).catch(e => { if (!off) setErr(errorText(e)) })
    return () => { off = true }
  }, [fetch, run])
  const more = () => {
    if (!page?.cursor || busy) return
    setBusy(true); setErr('')
    run(() => fetch(page.cursor)).then(p => setPage(prev => ({ items: [...(prev?.items ?? []), ...p.items], cursor: p.cursor })))
      .catch(e => setErr(errorText(e))).finally(() => setBusy(false))
  }
  return { page, busy, err, more }
}

function MoreButton({ cursor, busy, onMore }: { cursor: string | null | undefined; busy: boolean; onMore: () => void }) {
  if (!cursor) return null
  return <button type="button" className="btn" onClick={onMore} disabled={busy}>{busy ? t('Chargement…') : t('Page suivante')}</button>
}

function ClipsList({ account, onLaunch }: { account: TwitchAccount; onLaunch: (clips: TwitchClip[]) => void }) {
  const [period, setPeriod] = useState<TwitchPeriod>(TWITCH_DEFAULT_PERIOD)
  const [picked, setPicked] = useState<TwitchClip[]>([])
  const ids = picked.map(c => c.id)
  const toggle = (c: TwitchClip) => {
    const next = toggleClip(ids, c.id)
    setPicked(prev => next.map(id => prev.find(p => p.id === id) ?? c))
  }
  const bar = (
    <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
      <button type="button" className="btn btn-primary" disabled={!picked.length} onClick={() => onLaunch(picked)}>
        <Icon name="bolt" />{t('Lancer ({n}/{max})', { n: picked.length, max: TWITCH_CLIPS_MAX })}
      </button>
      {picked.length >= TWITCH_CLIPS_MAX && <span className="small muted">{t(TWITCH_CLIPS_FULL)}</span>}
    </div>
  )
  return (
    <div className="col" style={{ gap: 10, minWidth: 0 }}>
      <div className="pc-filters" role="group" aria-label={t('Période')}>
        {TWITCH_PERIODS.map(([k, label]) => (
          <button key={k} type="button" className="chip" style={TAP_TARGET} aria-pressed={period === k} onClick={() => setPeriod(k)}>{t(label)}</button>
        ))}
      </div>
      <span className="small muted">{t('Clips de la chaîne, faits par tout le monde, du plus vu au moins vu. Cochez-en jusqu’à 10 : un projet par clip.')}</span>
      {bar}
      <ClipsPage key={period} accountId={account.id} period={period} picked={ids} onToggle={toggle} />
      {picked.length > 0 && bar}
    </div>
  )
}

function ClipsPage({ accountId, period, picked, onToggle }: {
  accountId: number; period: TwitchPeriod; picked: string[]; onToggle: (c: TwitchClip) => void
}) {
  const fetch = useCallback((after: string | null) => api.twitchClips(accountId, period, after), [accountId, period])
  const { page, busy, err, more } = usePages(fetch)
  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!page && !err && <div className="pc-results"><Skeleton h={84} n={4} /></div>}
      {page && !page.items.length && <Msg>{t('Aucun clip sur cette période.')}</Msg>}
      {page && page.items.length > 0 && (
        <ul className="pc-results" aria-label={t('Clips Twitch')}>
          {page.items.map(c => {
            const on = picked.includes(c.id)
            const can = canCheckClip(picked, c.id)
            return (
              <li key={c.id} className="pc-result-li">
                <label className="pc-result" style={{ cursor: can ? 'pointer' : 'not-allowed', opacity: can ? 1 : 0.6 }}>
                  <input type="checkbox" checked={on} disabled={!can} onChange={() => onToggle(c)}
                         style={{ inlineSize: 22, blockSize: 22, flex: 'none', alignSelf: 'center' }} />
                  <span className="pc-result-img" style={{ width: 112 }}>
                    {c.thumbnail_url && <img src={c.thumbnail_url} alt="" loading="lazy" />}<span className="pc-dur">{fmtTime(c.duration)}</span>
                  </span>
                  <span className="col" style={{ gap: 4, minWidth: 0, textAlign: 'start' }}>
                    <span className="strong pc-clamp2">{c.title || t('Clip sans titre')}</span>
                    {c.creator_name && <span className="small muted ellipsis">{t('Clip de {name}', { name: c.creator_name })}</span>}
                    <span className="small"><b>{t('{n} vues', { n: fmtCount(c.views) })}</b> <span className="muted">· {fmtDate(c.created_at)}</span></span>
                  </span>
                </label>
                {c.job_id && <JobLink id={c.job_id} />}
              </li>
            )
          })}
        </ul>
      )}
      <MoreButton cursor={page?.cursor} busy={busy} onMore={more} />
    </>
  )
}

function JobLink({ id }: { id: string }) {
  return (
    <span className="pc-result-links">
      <Link to={`${CLIP_ROOT}/${id}`} style={{ display: 'inline-flex', alignItems: 'center', ...TAP_TARGET }}>
        <span className="pc-has-job tiny"><Icon name="layers" size={13} />{t('Déjà un projet · ouvrir')}</span>
      </Link>
    </span>
  )
}

function VideosList({ account, maxMin, onLaunch }: {
  account: TwitchAccount; maxMin: number | null; onLaunch: (v: TwitchVideo, start: number, end: number) => void
}) {
  const fetch = useCallback((after: string | null) => api.twitchVideos(account.id, after), [account.id])
  const { page, busy, err, more } = usePages(fetch)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="col" style={{ gap: 10, minWidth: 0 }}>
      <span className="small muted">{t('Streams, temps forts et vidéos importées. Un stream est effacé par Twitch après 7 jours (60 pour une chaîne partenaire) : le serveur en garde une copie si la récupération est allumée dans Réglages.')}</span>
      {err && <Msg kind="err">{err}</Msg>}
      {!page && !err && <div className="pc-results"><Skeleton h={96} n={3} /></div>}
      {page && !page.items.length && <Msg>{t('Aucun stream sur cette chaîne.')}</Msg>}
      {page && page.items.length > 0 && (
        <ul className="pc-results" aria-label={t('Streams Twitch')}>
          {page.items.map(v => (
            <VideoRow key={v.id} v={v} account={account} open={open === v.id} maxMin={maxMin}
                      onToggle={() => setOpen(o => (o === v.id ? null : v.id))} onLaunch={(s, e) => onLaunch(v, s, e)} />
          ))}
        </ul>
      )}
      <MoreButton cursor={page?.cursor} busy={busy} onMore={more} />
    </div>
  )
}

function VideoRow({ v, account, open, maxMin, onToggle, onLaunch }: {
  v: TwitchVideo; account: TwitchAccount; open: boolean; maxMin: number | null; onToggle: () => void; onLaunch: (start: number, end: number) => void
}) {
  const cv = copyView(v.copy)
  const exp = v.copy.state === 'ready' ? null : expiryLine(videoExpiry(v, account.broadcaster_type))
  const usable = videoUsable(v)
  return (
    <li className="pc-result-li">
      <div className="pc-result" style={{ cursor: 'default' }}>
        <span className="pc-result-img" style={{ width: 112 }}>
          {v.thumbnail_url && <img src={v.thumbnail_url} alt="" loading="lazy" />}<span className="pc-dur">{fmtClock(v.duration)}</span>
        </span>
        <span className="col" style={{ gap: 4, minWidth: 0, textAlign: 'start' }}>
          <span className="strong pc-clamp2">{v.title || t('Stream sans titre')}</span>
          <span className="small muted">{t(TWITCH_TYPE_LABEL[v.type] ?? TWITCH_TYPE_LABEL.archive)} · {fmtDate(v.created_at)}</span>
          {v.live
            ? <Pill tone="danger" dot>{t('En direct')}</Pill>
            : <span className="small" style={{ color: toneColor(cv.tone) }}>{t(cv.text, cv.vars)}</span>}
          {exp && <span className="small" style={{ color: toneColor(exp.tone) }}>{t(exp.text, exp.vars)}</span>}
          {cv.note && <span className="tiny muted">{cv.note}</span>}
        </span>
      </div>
      <span className="pc-result-links">
        <button type="button" className="btn" aria-expanded={open} disabled={!usable.ok} onClick={onToggle}>
          <Icon name="clock" />{t('Choisir un passage')}
        </button>
        {v.has_job && <span className="tiny muted">{t('Déjà un projet sur ce stream')}</span>}
      </span>
      {!usable.ok && <span className="tiny muted">{t(usable.reason)}</span>}
      {open && usable.ok && (maxMin == null ? <Skeleton h={120} /> : <PassageForm video={v} maxMin={maxMin} onNext={onLaunch} />)}
    </li>
  )
}

function PassageForm({ video, maxMin, onNext }: { video: TwitchVideo; maxMin: number; onNext: (start: number, end: number) => void }) {
  const [value, setValue] = useState(() => defaultPassage(video.duration, maxMin))
  const check = checkPassage(value, { maxMin, duration: video.duration })
  const submit = (e: React.FormEvent) => { e.preventDefault(); if (check.ok) onNext(check.start, check.end) }
  return (
    <form className="col" style={{ gap: 8 }} onSubmit={submit} aria-label={t('Passage du stream')}>
      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
        {(['start', 'end'] as const).map(k => (
          <label key={k} className="field" style={{ flex: '1 1 120px', minWidth: 0 }}>{k === 'start' ? t('Début') : t('Fin')}
            <input className="input" autoComplete="off" spellCheck={false} placeholder="m:ss" value={value[k]}
                   onChange={e => setValue(prev => ({ ...prev, [k]: e.target.value }))} />
          </label>
        ))}
      </div>
      <span className="tiny muted">{t('m:ss ou h:mm:ss · {max} min au plus · stream de {duration}', { max: maxMin, duration: fmtClock(video.duration) })}</span>
      {!check.ok && <Msg kind="err">{t(check.text, check.vars)}</Msg>}
      <button type="submit" className="btn btn-primary" disabled={!check.ok}>{t('Continuer')}</button>
    </form>
  )
}

function QuotaNote({ line }: { line: QuotaLine }) {
  return <Msg kind={line.tone === 'danger' ? 'err' : 'info'}>{t(line.text, line.vars)}</Msg>
}

/** Options du découpage (les mêmes que Nouveau), puis lancement ; les clips refusés par une limite restent affichés. */
function LaunchSheet({ launch, onClose }: { launch: TwitchLaunch; onClose: () => void }) {
  const run = useAdmin()
  const nav = useNavigate()
  const [settings, setSettings] = useState<LaunchSettings | null>(null)
  const [opts, setOpts] = useState<Options | null>(null)
  const [err, setErr] = useState('')
  const [sending, setSending] = useState(false)
  const [refused, setRefused] = useState<TwitchClipJobs['refused']>(null)
  const loadSettings = useCallback(() => {
    run(api.getSettings).then(s => { setSettings(s); setOpts(o => o ?? optionsOf(s)) }).catch(e => setErr(errorText(e)))
  }, [run])
  useEffect(loadSettings, [loadSettings])
  const hasKey = claudeReady(settings)
  const auto = useAutoSchedule(!!opts && launchMode(opts, hasKey) === 'ai')
  const tooLong = launch.kind === 'vod' ? sourceTooLong({ duration: launch.end - launch.start }, settings) : null
  const blocked = quotaLines(settings?.quota).filter(l => l.tone !== 'muted')
  const start = async () => {
    if (!opts || auto.problems.length) return
    setErr(''); setSending(true)
    const sent = launchOptions(opts, { hasKey, auto: auto.payload() })
    try {
      if (launch.kind === 'vod') {
        const body = { ...sent, account_id: launch.account_id, start: launch.start, end: launch.end }
        const job = await run(() => api.createTwitchVodJob(launch.video.id, body))
        nav(`${CLIP_ROOT}/${job.id}`)
        return
      }
      const body = { ...sent, account_id: launch.account_id, clip_ids: launch.clips.map(c => c.id) }
      const r = await run(() => api.createTwitchClipJobs(body))
      if (r.refused) { setRefused(r.refused); setSending(false); return }
      nav(r.items.length === 1 ? `${CLIP_ROOT}/${r.items[0].id}` : `${CLIP_ROOT}?onglet=projets`)
    } catch (e) {
      setErr(errorText(e)); setSending(false)
      if (e instanceof ApiError && clipErrorCode(e.data) === CLIP_ERROR.quota) loadSettings()
    }
  }
  const refusedText = refusedLine(refused)
  const title = launchTitle(launch)
  return (
    <Sheet title={t('Nouveau projet')} onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 16 }}>
        <span className="strong">{t(title.text, title.vars)}</span>
        {launch.kind === 'clips' && (
          <ul className="small muted" style={{ margin: 0, paddingInlineStart: 18 }}>
            {launch.clips.map(c => <li key={c.id} className="ellipsis">{c.title || t('Clip sans titre')} · {fmtTime(c.duration)}</li>)}
          </ul>
        )}
        {refusedText && (
          <>
            <Msg kind="info">{t(refusedText.text, refusedText.vars)}</Msg>
            <Link className="btn btn-primary" to={`${CLIP_ROOT}?onglet=projets`}>{t('Voir les projets')}</Link>
          </>
        )}
        {err && <Msg kind="err">{err}</Msg>}
        {tooLong && <QuotaNote line={tooLong} />}
        {!err && blocked.map(l => <QuotaNote key={l.text} line={l} />)}
        {!refusedText && opts && (
          <OptionsForm value={opts} onChange={setOpts} hasKey={hasKey} auto={auto}
                       duration={launch.kind === 'vod' ? launch.end - launch.start : null} />
        )}
        {!refusedText && !opts && !err && <Skeleton h={160} />}
        {!refusedText && (
          <div className="pc-sheet-actions">
            <button type="button" className="btn btn-primary btn-block btn-lg" onClick={start}
                    disabled={!opts || sending || !!tooLong || !canLaunch(settings?.quota) || auto.problems.length > 0}>
              <Icon name="bolt" />{sending ? t('Envoi…') : t('Lancer le découpage')}
            </button>
          </div>
        )}
      </div>
    </Sheet>
  )
}
