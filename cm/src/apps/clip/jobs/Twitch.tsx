// Clip Maker → Nouveau, source Twitch : chaîne, clips faits par tout le monde en grille de vignettes à cocher (un projet
// par clip, 10 au plus) avec une barre d'action collée en bas, streams de la chaîne et passage à découper. Règles dans
// core/apps/clip/jobs/clip-twitch.ts ; la connexion des chaînes se fait dans Mes réseaux.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Avatar, Empty, Icon, Msg, Seg, Skeleton } from '../../../ui/ui'
import { useAdmin } from '../../espace/settings'
import { Pill, toneColor } from '../../../ui/pill'
import { locale, t } from '../../../lib/i18n'
import { fmtCount, fmtTime, type LaunchSettings } from '../../../core/apps/clip/jobs/clip.ts'
import { TWITCH_ERROR_LABEL, TWITCH_RETURN_PATH, twitchName, type TwitchAccount, type TwitchAccounts } from '../../../core/socle/twitch.ts'
import {
  TWITCH_CLIPS_FULL, TWITCH_CLIPS_MAX, TWITCH_DEFAULT_PERIOD, TWITCH_PERIODS, TWITCH_TYPE_LABEL, canCheckClip, checkPassage, copyView,
  defaultPassage, expiryLine, fmtClock, pickTwitchAccount, toggleClip, videoExpiry, videoUsable,
  type TwitchClip, type TwitchLaunch, type TwitchPage, type TwitchPeriod, type TwitchVideo,
} from '../../../core/apps/clip/jobs/clip-twitch.ts'
import * as api from '../api'
import { CLIP_ROOT } from './home-parts'
import { TwitchLaunchSheet, twitchErrorText } from './TwitchLaunch'

const fmtDate = (iso: string | null) => {
  if (!iso) return ''
  const d = new Date(iso)
  const year = d.getFullYear() !== new Date().getFullYear() ? 'numeric' : undefined
  return d.toLocaleDateString(locale(), { day: 'numeric', month: 'short', year })
}

export default function TwitchPanel({ data, loadErr, settings, blocked }: {
  data: TwitchAccounts | null; loadErr: string; settings: LaunchSettings | null
  /** Plus de lancement possible aujourd'hui : cases et boutons de lancement désactivés. */
  blocked: boolean
}) {
  const [chosen, setChosen] = useState<number | null>(null)
  const [view, setView] = useState<'clips' | 'videos'>('clips')
  const [launch, setLaunch] = useState<TwitchLaunch | null>(null)
  const id = data ? pickTwitchAccount(data.accounts, chosen) : null
  const account = data?.accounts.find(a => a.id === id) ?? null
  if (loadErr) return <Msg kind="err">{loadErr}</Msg>
  if (!data) return <Skeleton h={120} />
  if (!account) {
    return (
      <Empty title={t('Aucune chaîne Twitch connectée')} icon="video">
        <p>{t('Connectez votre chaîne dans Mes réseaux pour faire des clips verticaux de ses clips et de vos streams.')}</p>
        <Link className="btn btn-primary" to={TWITCH_RETURN_PATH}>{t('Connecter Twitch')}</Link>
      </Empty>
    )
  }
  return (
    <section className="col pc-twitch" aria-label={t('Twitch')}>
      <div className="pc-channel">
        <Avatar src={account.profile_image_url} name={twitchName(account)} />
        <div className="grow col" style={{ minWidth: 0, gap: 0 }}>
          {data.accounts.length > 1
            ? <label className="pc-channel-pick"><span className="tiny muted">{t('Chaîne')}</span>
                <select value={account.id} onChange={e => setChosen(Number(e.target.value))}>
                  {data.accounts.map(a => <option key={a.id} value={a.id}>{twitchName(a)}</option>)}
                </select>
              </label>
            : <><span className="tiny muted">{t('Chaîne')}</span><b className="ellipsis">{twitchName(account)}</b></>}
        </div>
        <Link className="small pc-link44" to={TWITCH_RETURN_PATH}>{t('Mes réseaux')}</Link>
      </div>
      {account.status !== 'ok' && <Msg kind="err">{t(TWITCH_ERROR_LABEL.twitch_reconnect)}</Msg>}
      <div className="pc-seg-full">
        <Seg label={t('Contenus Twitch')} value={view} options={[['clips', t('Clips')], ['videos', t('Streams')]]} onChange={setView} />
      </div>
      {view === 'clips'
        ? <ClipsView key={account.id} account={account} blocked={blocked} onLaunch={clips => setLaunch({ kind: 'clips', account_id: account.id, clips })} />
        : <VideosView key={account.id} account={account} maxMin={settings?.max_source_min ?? null} blocked={blocked}
                      onLaunch={(video, start, end) => setLaunch({ kind: 'vod', account_id: account.id, video, start, end })} />}
      {launch && <TwitchLaunchSheet launch={launch} onClose={() => setLaunch(null)} />}
    </section>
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
    run(() => fetch(null)).then(p => { if (!off) setPage(p) }).catch(e => { if (!off) setErr(twitchErrorText(e)) })
    return () => { off = true }
  }, [fetch, run])
  const more = () => {
    if (!page?.cursor || busy) return
    setBusy(true); setErr('')
    run(() => fetch(page.cursor)).then(p => setPage(prev => ({ items: [...(prev?.items ?? []), ...p.items], cursor: p.cursor })))
      .catch(e => setErr(twitchErrorText(e))).finally(() => setBusy(false))
  }
  return { page, busy, err, more }
}

function MoreButton({ cursor, busy, onMore, label }: { cursor: string | null | undefined; busy: boolean; onMore: () => void; label: string }) {
  if (!cursor) return null
  return <button type="button" className="btn pc-more" onClick={onMore} disabled={busy}>{busy ? t('Chargement…') : label}</button>
}

function ClipsView({ account, blocked, onLaunch }: { account: TwitchAccount; blocked: boolean; onLaunch: (clips: TwitchClip[]) => void }) {
  const [period, setPeriod] = useState<TwitchPeriod>(TWITCH_DEFAULT_PERIOD)
  const [picked, setPicked] = useState<TwitchClip[]>([])
  const ids = picked.map(c => c.id)
  const toggle = (c: TwitchClip) => {
    const next = toggleClip(ids, c.id)
    setPicked(prev => next.map(id => prev.find(p => p.id === id) ?? c))
  }
  const n = picked.length
  return (
    <div className="col pc-twitch-view">
      <div className="pc-twitch-head">
        <span className="small muted">{t('Faits par tout le monde, du plus vu au moins vu.')}</span>
        <label className="pc-pick">
          <span className="pc-hidden">{t('Période')}</span>
          <select value={period} onChange={e => setPeriod(e.target.value as TwitchPeriod)}>
            {TWITCH_PERIODS.map(([k, label]) => <option key={k} value={k}>{t(label)}</option>)}
          </select>
          <Icon name="down" size={14} />
        </label>
      </div>
      <ClipsGrid key={period} accountId={account.id} period={period} picked={ids} blocked={blocked} onToggle={toggle} />
      <div className="pc-actionbar" role="region" aria-label={t('Clips choisis')}>
        <span className="grow col" style={{ gap: 0, minWidth: 0 }}>
          <b>{n === 0 ? t('Aucun clip choisi') : n === 1 ? t('1 clip choisi') : t('{n} clips choisis', { n })}</b>
          <span className="tiny muted">{n >= TWITCH_CLIPS_MAX ? t(TWITCH_CLIPS_FULL) : t('Un projet par clip · {max} au plus', { max: TWITCH_CLIPS_MAX })}</span>
        </span>
        <button type="button" className="btn btn-primary" disabled={!n || blocked} onClick={() => onLaunch(picked)}>{t('Continuer')}</button>
      </div>
    </div>
  )
}

function ClipsGrid({ accountId, period, picked, blocked, onToggle }: {
  accountId: number; period: TwitchPeriod; picked: string[]; blocked: boolean; onToggle: (c: TwitchClip) => void
}) {
  const fetch = useCallback((after: string | null) => api.twitchClips(accountId, period, after), [accountId, period])
  const { page, busy, err, more } = usePages(fetch)
  return (
    <>
      {err && <Msg kind="err">{err}</Msg>}
      {!page && !err && <div className="pc-clip-grid"><Skeleton h={120} n={4} /></div>}
      {page && !page.items.length && <Empty title={t('Aucun clip sur cette période')} icon="video">{t('Choisissez une période plus longue.')}</Empty>}
      {page && page.items.length > 0 && (
        <ul className="pc-clip-grid" aria-label={t('Clips Twitch')}>
          {page.items.map(c => {
            const on = picked.includes(c.id)
            const can = !blocked && canCheckClip(picked, c.id)
            return (
              <li key={c.id} className="pc-tclip" data-on={on || undefined} data-off={!can || undefined}>
                <label>
                  <span className="pc-thumb">
                    {c.thumbnail_url && <img src={c.thumbnail_url} alt="" loading="lazy" />}
                    <input type="checkbox" checked={on} disabled={!can} onChange={() => onToggle(c)} aria-label={t('Choisir ce clip')} />
                    <span className="pc-dur">{fmtTime(c.duration)}</span>
                  </span>
                  <span className="strong small pc-clamp2">{c.title || t('Clip sans titre')}</span>
                  <span className="tiny muted">{t('{n} vues', { n: fmtCount(c.views) })} · {fmtDate(c.created_at)}</span>
                  {c.creator_name && <span className="tiny muted ellipsis">{t('Clip de {name}', { name: c.creator_name })}</span>}
                </label>
                {c.job_id && <Link className="pc-has-job" to={`${CLIP_ROOT}/${c.job_id}`}><Icon name="layers" size={13} />{t('Déjà un projet · ouvrir')}</Link>}
              </li>
            )
          })}
        </ul>
      )}
      <MoreButton cursor={page?.cursor} busy={busy} onMore={more} label={t('Plus de clips')} />
    </>
  )
}

function VideosView({ account, maxMin, blocked, onLaunch }: {
  account: TwitchAccount; maxMin: number | null; blocked: boolean; onLaunch: (v: TwitchVideo, start: number, end: number) => void
}) {
  const fetch = useCallback((after: string | null) => api.twitchVideos(account.id, after), [account.id])
  const { page, busy, err, more } = usePages(fetch)
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="col pc-twitch-view">
      <span className="small muted">{t('Streams, temps forts et vidéos importées. Un stream est effacé par Twitch après 7 jours (60 pour une chaîne partenaire) : le serveur en garde une copie si la récupération est allumée dans Réglages.')}</span>
      {err && <Msg kind="err">{err}</Msg>}
      {!page && !err && <div className="pc-results"><Skeleton h={96} n={3} /></div>}
      {page && !page.items.length && <Empty title={t('Aucun stream sur cette chaîne')} icon="video" />}
      {page && page.items.length > 0 && (
        <ul className="pc-results" aria-label={t('Streams Twitch')}>
          {page.items.map(v => (
            <VideoRow key={v.id} v={v} account={account} open={open === v.id} maxMin={maxMin} blocked={blocked}
                      onToggle={() => setOpen(o => (o === v.id ? null : v.id))} onLaunch={(s, e) => onLaunch(v, s, e)} />
          ))}
        </ul>
      )}
      <MoreButton cursor={page?.cursor} busy={busy} onMore={more} label={t('Plus de streams')} />
    </div>
  )
}

function VideoRow({ v, account, open, maxMin, blocked, onToggle, onLaunch }: {
  v: TwitchVideo; account: TwitchAccount; open: boolean; maxMin: number | null; blocked: boolean; onToggle: () => void; onLaunch: (start: number, end: number) => void
}) {
  const cv = copyView(v.copy)
  const exp = v.copy.state === 'ready' ? null : expiryLine(videoExpiry(v, account.broadcaster_type))
  const usable = videoUsable(v)
  return (
    <li className="pc-vrow">
      <div className="pc-vrow-main">
        <span className="pc-thumb pc-thumb-sm">
          {v.thumbnail_url && <img src={v.thumbnail_url} alt="" loading="lazy" />}<span className="pc-dur">{fmtClock(v.duration)}</span>
        </span>
        <span className="col" style={{ gap: 4, minWidth: 0 }}>
          <span className="strong small pc-clamp2">{v.title || t('Stream sans titre')}</span>
          <span className="tiny muted">{t(TWITCH_TYPE_LABEL[v.type] ?? TWITCH_TYPE_LABEL.archive)} · {fmtDate(v.created_at)}</span>
          {v.live
            ? <span><Pill tone="danger" dot>{t('En direct')}</Pill></span>
            : <span className="tiny" style={{ color: toneColor(cv.tone) }}>{t(cv.text, cv.vars)}</span>}
          {exp && <span className="tiny" style={{ color: toneColor(exp.tone) }}>{t(exp.text, exp.vars)}</span>}
          {cv.note && <span className="tiny muted">{cv.note}</span>}
          {v.has_job && <span className="tiny muted">{t('Déjà un projet sur ce stream')}</span>}
        </span>
      </div>
      <button type="button" className="btn pc-btn44" aria-expanded={open} disabled={!usable.ok} onClick={onToggle}>
        <Icon name="clock" />{t('Choisir un passage')}
      </button>
      {!usable.ok && <span className="tiny muted">{t(usable.reason)}</span>}
      {open && usable.ok && (maxMin == null ? <Skeleton h={120} /> : <PassageForm video={v} maxMin={maxMin} blocked={blocked} onNext={onLaunch} />)}
    </li>
  )
}

function PassageForm({ video, maxMin, blocked, onNext }: { video: TwitchVideo; maxMin: number; blocked: boolean; onNext: (start: number, end: number) => void }) {
  const [value, setValue] = useState(() => defaultPassage(video.duration, maxMin))
  const check = checkPassage(value, { maxMin, duration: video.duration })
  const submit = (e: React.FormEvent) => { e.preventDefault(); if (check.ok && !blocked) onNext(check.start, check.end) }
  return (
    <form className="col pc-passage" onSubmit={submit} aria-label={t('Passage du stream')}>
      <div className="pc-passage-fields">
        {(['start', 'end'] as const).map(k => (
          <label key={k} className="field">{k === 'start' ? t('Début') : t('Fin')}
            <input className="input" autoComplete="off" spellCheck={false} placeholder="m:ss" value={value[k]}
                   aria-invalid={!check.ok} onChange={e => setValue(prev => ({ ...prev, [k]: e.target.value }))} />
          </label>
        ))}
      </div>
      <span className="tiny muted">{t('m:ss ou h:mm:ss · {max} min au plus · stream de {duration}', { max: maxMin, duration: fmtClock(video.duration) })}</span>
      {!check.ok && <span className="tiny field-err" role="alert">{t(check.text, check.vars)}</span>}
      <button type="submit" className="btn btn-primary" disabled={!check.ok || blocked}>{t('Continuer')}</button>
    </form>
  )
}
