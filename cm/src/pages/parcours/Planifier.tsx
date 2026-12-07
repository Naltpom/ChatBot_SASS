// Parcours « planifier » (cm/src/parcours.ts ; docs/CM.md « Parcours d'inscription ») : on programme d'abord, on
// s'inscrit après.
// 1. La vidéo, le titre, la légende, le jour et l'heure (20 minutes au moins). Au clic, l'API crée un compte
//    provisoire lié à ce navigateur, et la vidéo part dans sa zone temporaire (rien ne reste sur l'appareil).
// 2. Où publier : connexion du compte TikTok, YouTube ou Instagram (vraie connexion chez la plateforme, retour ici),
//    réglages obligatoires du réseau (mêmes panneaux que « Nouvelle publication »), puis « Planifier ».
// 3. Le planning, avec le bandeau « Il vous reste 15 minutes… » et son compte à rebours : compte (e-mail ou Google),
//    vos informations, Google Drive. Le Drive connecté, l'inscription est finalisée : la vidéo part dans le Drive et
//    le planning normal s'ouvre. Temps écoulé : tout est effacé côté serveur, l'écran le dit clairement.
// La publication ne part jamais tant que l'inscription n'est pas finalisée (règle du serveur).
import { confirmDialog } from '../../components/confirm'
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import {
  ApiError, creatorInfo, PLATFORM_LABEL, PLATFORMS, putPart, startDriveOAuth, startOAuth,
  type Account, type CreatorInfo, type Platform,
} from '../../api'
import {
  abandonJourney, claimJourneyAccount, claimJourneyGoogle, createJourneyVideo, finaliseJourney, getIdentity, getJourney, scheduleJourney,
  startJourney, type Identity, type JourneyState, type JourneyVideo,
} from '../../api/parcours'
import { Avatar, Icon, Loading, Msg } from '../../components/ui'
import { PlatformLogo } from '../../components/PlatformLogo'
import { DateParts } from '../../components/DateParts'
import GoogleButton from '../../components/GoogleButton'
import { PasswordInput } from '../auth/fields'
import { IdentityStep } from '../Welcome'
import { apiOptions, defaults, type Opts } from '../Composer'
import { COMPOSER } from '../../composer/platforms'
import { cap, fmtDateTime, fmtDuration, fmtSize, relDay } from '../../format'
import { useSession } from '../../session'
import { useChangedOrMount } from '../../hooks'
import { JOURNEY_PATHS } from '../../parcours'
import { clearExpired, clockSkew, defaultPlannedAt, expiredJourney, markExpired, minutesLeft, remaining, tooSoon, urgency } from '../../parcours-logic'
import { JourneyFrame, openPlanning, useNoIndex } from './shared'
import { t } from '../../i18n'
import { platformDef, PLATFORM_IDS } from '../../platforms'
import { isOAuth } from '../../core/platforms.ts'

const DEFAULT_LEAD = 20
const DEFAULT_MAX = 1024 * 1024 * 1024
const keyOf = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
/** Type de compte attendu (clé i18n du registre commun). */
const hint = (p: Platform) => platformDef(p).signupHint

function useNow(every = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const h = window.setInterval(() => setNow(Date.now()), every); return () => window.clearInterval(h) }, [every])
  return now
}

function Steps({ step }: { step: number }) {
  const labels = ['Votre vidéo', 'Où publier', 'Votre compte']
  return (
    <ol className="reg-steps" aria-label={t('Étapes')}>
      {labels.map((l, i) => <li key={l} className={i + 1 <= step ? 'on' : ''} aria-current={i + 1 === step ? 'step' : undefined}>{t(l)}</li>)}
    </ol>
  )
}

export default function Planifier() {
  useNoIndex()
  const { me, launch, ready, refresh } = useSession()
  const [st, setSt] = useState<JourneyState | null>(null)
  const [skew, setSkew] = useState(0)
  const [expired, setExpired] = useState(() => expiredJourney() === 'planifier')
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const provisional = launch?.access === 'provisional'

  const load = useCallback(() => getJourney()
    // Plus rien ne manque (Drive connecté avant la fin d'une autre étape) : on finalise tout de suite.
    .then(s => (s.provisional && !s.missing.length ? finaliseJourney().then(f => ({ s, finalised: f.finalised })) : { s, finalised: false }))
    .then(({ s, finalised }) => {
      if (finalised) { openPlanning(); return }
      if (s.provisional) { setSt(s); setSkew(clockSkew(s.now, Date.now())) } else setSt(null)
      setErr('')
    })
    .catch(e => {
      const ae = e as ApiError
      if (ae.status === 410) { markExpired('planifier'); setExpired(true) }
      else if (ae.status === 401) { setSt(cur => { if (cur?.window_started_at) { markExpired('planifier'); setExpired(true) } return null }) }
      else setErr(ae.message)
    })
    .finally(() => setLoading(false)), [])
  const loadAsked = useChangedOrMount(ready, provisional, expired, load)
  if (loadAsked && ready && !(provisional && !expired)) setLoading(false)
  useEffect(() => { if (ready && provisional && !expired) load() }, [ready, provisional, expired, load])

  if (ready && me && launch && !provisional) return <Navigate to="/planning" replace />
  if (provisional && launch?.journey && launch.journey !== 'planifier') return <Navigate to={JOURNEY_PATHS[launch.journey]} replace />

  const restart = async () => {
    await abandonJourney().catch(() => { /* déjà effacé */ })
    clearExpired()
    setExpired(false); setSt(null)
    await refresh()
  }
  const onExpired = () => { markExpired('planifier'); setExpired(true) }

  if (expired) return <Expired onRestart={restart} />
  if (!ready || loading) return <JourneyFrame><Loading /></JourneyFrame>
  const v = st?.video
  const uploaded = !!v && v.received_bytes >= v.video_size
  return (
    <JourneyFrame wide={!!v?.scheduled}>
      {err && <Msg kind="err">{err}</Msg>}
      {!uploaded || !v ? <VideoStep st={st} provisional={provisional} refresh={refresh} onDone={load} />
        : !v.scheduled ? <AccountsStep st={st} video={v} onState={setSt} />
        : <PlanningStep st={st} video={v} skew={skew} onState={setSt} reload={load} onExpired={onExpired} onRestart={restart} />}
    </JourneyFrame>
  )
}

// ------------------------------------------------------------ 1. La vidéo ---

function VideoStep({ st, provisional, refresh, onDone }: { st: JourneyState | null; provisional: boolean; refresh: () => Promise<void>; onDone: () => Promise<void> }) {
  const nav = useNavigate()
  const lead = st?.limits.min_lead_minutes ?? DEFAULT_LEAD
  const max = st?.limits.max_upload_bytes ?? DEFAULT_MAX
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [duration, setDuration] = useState<number | null>(null)
  const [title, setTitle] = useState(st?.video?.title || '')
  const [caption, setCaption] = useState(st?.video?.caption || '')
  const [at, setAt] = useState<Date>(() => (st?.planned_at ? new Date(st.planned_at) : defaultPlannedAt(Date.now(), lead)))
  const [progress, setProgress] = useState<number | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])
  const pick = (f: File | null) => {
    setErr(''); setFile(f); setDuration(null)
    setPreview(f ? URL.createObjectURL(f) : null)
    if (f && !title.trim()) setTitle(f.name.replace(/\.[^.]+$/, '').replaceAll(/[_-]+/g, ' ').slice(0, 200))
  }
  const missing = [!file && t('la vidéo'), !title.trim() && t('le titre')].filter(Boolean) as string[]
  const now = useNow(30_000)
  const soon = tooSoon(at, now, lead)
  const busy = progress != null

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!file || missing.length) return
    if (file.size > max) { setErr(t('Vidéo trop volumineuse ({max} au plus).', { max: fmtSize(max) })); return }
    if (tooSoon(at, Date.now(), lead)) { setErr(t('Choisissez une heure au moins {n} minutes après maintenant : le temps de finaliser votre inscription.', { n: lead })); return }
    setErr(''); setProgress(0)
    try {
      if (!provisional) {
        const r = await startJourney('planifier')
        if (r.redirect) { nav(r.redirect, { replace: true }); return }
        if (r.journey && r.journey !== 'planifier') { nav(JOURNEY_PATHS[r.journey], { replace: true }); return }
      }
      const plan = await createJourneyVideo({ file_name: file.name, video_size: file.size, title: title.trim(), caption, scheduled_at: at.toISOString() })
      for (let i = 0; i < plan.part_count; i++) {
        await putPart(plan.post_id, i, file.slice(i * plan.part_size, Math.min(file.size, (i + 1) * plan.part_size)))
        setProgress((i + 1) / plan.part_count)
      }
      await refresh()          // la session sait maintenant qu'elle est celle d'un compte provisoire
      await onDone()
    } catch (e) {
      setErr((e as Error).message)
    } finally { setProgress(null) }
  }

  return (
    <form className="col" style={{ gap: 16 }} onSubmit={submit}>
      <Steps step={1} />
      <div className="col" style={{ gap: 6 }}>
        <h1>{t('Planifiez votre vidéo')}</h1>
        <p className="muted">{t('Sans créer de compte d’abord : choisissez la vidéo, écrivez la légende, choisissez l’heure. Le compte se crée juste après.')}</p>
      </div>
      {st?.video && !file && <Msg>{t('Choisissez de nouveau la vidéo : l’envoi précédent n’est pas allé au bout.')}</Msg>}
      <section className="card col" style={{ gap: 12 }} aria-label={t('Vidéo')}>
        {file && <span className="small"><span className="strong">{file.name}</span> <span className="muted">· {fmtSize(file.size)} · {fmtDuration(duration)}</span></span>}
        {preview && (
          <video src={preview} controls muted playsInline preload="metadata" onLoadedMetadata={e => setDuration(e.currentTarget.duration)}
                 style={{ width: '100%', maxHeight: 360, borderRadius: 12, background: '#000' }} />
        )}
        <label className="btn">
          <Icon name="upload" />{file ? t('Autre fichier') : t('Choisir la vidéo')}
          <input type="file" accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm" disabled={busy} className="sr-only"
                 onChange={e => pick(e.target.files?.[0] || null)} />
        </label>
        {!file && <span className="tiny muted" style={{ textAlign: 'center' }}>{t('MP4 ou MOV, vertical, {max} au plus', { max: fmtSize(max) })}</span>}
      </section>
      <label className="field" htmlFor="pc-title">{t('Titre')}
        <input id="pc-title" className="input" value={title} maxLength={200} disabled={busy} onChange={e => setTitle(e.target.value)} placeholder={t('Ex. : Tuto coiffure en 30 secondes')} />
      </label>
      <label className="field" htmlFor="pc-caption">{t('Légende')}
        <textarea id="pc-caption" className="textarea" rows={4} value={caption} maxLength={2200} disabled={busy} onChange={e => setCaption(e.target.value)}
                  placeholder={t('Le texte sous la vidéo, avec vos #hashtags')} />
      </label>
      <DateParts label={t('Jour et heure de publication')} value={at} onChange={setAt} disabled={busy} />
      {soon && <p className="small" style={{ color: 'var(--danger)', margin: 0 }}>{t('Au moins {n} minutes après maintenant : le temps de finaliser votre inscription.', { n: lead })}</p>}
      {err && <Msg kind="err">{err}</Msg>}
      {busy && (
        <div className="col" style={{ gap: 6 }} role="status">
          <span className="small">{t('Envoi de la vidéo… {p} %', { p: Math.round((progress || 0) * 100) })}</span>
          <span className="pc-bar"><span style={{ width: `${Math.round((progress || 0) * 100)}%` }} /></span>
        </div>
      )}
      <button className="btn btn-primary btn-lg btn-block" disabled={busy || missing.length > 0}>{t('Continuer : choisir où publier')}</button>
      {missing.length > 0 && <p className="tiny muted" style={{ textAlign: 'center' }}>{t('Il manque : {items}.', { items: missing.join(', ') })}</p>}
      <p className="tiny muted" style={{ textAlign: 'center' }}>{t('La vidéo est gardée sur les serveurs de Chapote le temps de votre inscription, puis rangée dans votre Google Drive.')}</p>
    </form>
  )
}

// -------------------------------------------------------- 2. Où publier ---

function AccountsStep({ st, video: v, onState }: { st: JourneyState; video: JourneyVideo; onState: (s: JourneyState) => void }) {
  const lead = st.limits.min_lead_minutes
  const now = useNow(30_000)
  const [picked, setPicked] = useState<string[]>(() => st.accounts.filter(a => a.can_publish).map(keyOf))
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  const [creators, setCreators] = useState<Record<string, CreatorInfo | 'loading' | { error: string }>>({})
  const [at, setAt] = useState<Date>(() => (st.planned_at ? new Date(st.planned_at) : defaultPlannedAt(Date.now(), lead)))
  const [busy, setBusy] = useState(false)
  const [clickedAt, setClickedAt] = useState(0)
  const [err, setErr] = useState('')
  const chosen = st.accounts.filter(a => picked.includes(keyOf(a)))
  const optOf = (a: Account) => opts[keyOf(a)] ?? defaults(a)
  const set = <T extends Opts>(a: Account, p: Partial<T>) => setOpts(o => ({ ...o, [keyOf(a)]: { ...optOf(a), ...p } as Opts }))

  // TikTok : options du créateur relues à chaque choix du compte (règles de partage de TikTok).
  const unread = chosen.filter(a => COMPOSER[a.platform].needsCreatorInfo && !creators[keyOf(a)])
  if (unread.length) setCreators(c => { const n = { ...c }; for (const a of unread) n[keyOf(a)] = 'loading'; return n })
  const asked = useRef(new Set<string>())
  useEffect(() => {
    for (const a of st.accounts) {
      const k = keyOf(a)
      if (creators[k] !== 'loading' || asked.current.has(k)) continue
      asked.current.add(k)
      creatorInfo(a.id).then(ci => setCreators(c => ({ ...c, [k]: ci })))
        .catch(e => setCreators(c => ({ ...c, [k]: { error: (e as Error).message } })))
    }
  }, [creators, st.accounts])

  const problems = useMemo(() => {
    const out: string[] = []
    if (!chosen.length) out.push(t('choisissez au moins un compte'))
    for (const a of chosen) {
      // Problème du compte dans le parcours (TikTok : options du créateur, visibilité ; YouTube : public enfant).
      const name = a.name || PLATFORM_LABEL[a.platform]
      const p = COMPOSER[a.platform].journey?.problem(optOf(a), creators[keyOf(a)])
      if (p === 'reading') out.push(t('{account} : lecture des options en cours', { account: name }))
      else if (p === 'cannot_post') out.push(t('{account} : publication impossible pour le moment', { account: name }))
      else if (p === 'privacy') out.push(t('{account} : choisissez qui peut voir la vidéo', { account: name }))
      else if (p === 'kids') out.push(t('{account} : indiquez si la vidéo est conçue pour les enfants', { account: name }))
    }
    if (tooSoon(at, Math.max(now, clickedAt), lead)) out.push(t('une heure au moins {n} minutes après maintenant', { n: lead }))
    return out
  }, [chosen, opts, creators, at, lead, now, clickedAt]) // eslint-disable-line react-hooks/exhaustive-deps -- optOf, recréée à chaque rendu, ne lit que opts, déjà au tableau

  const connect = async (p: Platform) => {
    setErr('')
    try { const { authorize_url } = await startOAuth(p, null); window.location.assign(authorize_url) }
    catch (e) { setErr((e as Error).message) }
  }
  const plan = async () => {
    if (problems.length) return
    const n = Date.now()
    if (tooSoon(at, n, lead)) { setClickedAt(n); return }
    setBusy(true); setErr('')
    try {
      onState(await scheduleJourney({ scheduled_at: at.toISOString(),
        targets: chosen.map(a => ({ platform: a.platform, account_id: a.id, options: apiOptions(a, optOf(a)) })) }))
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const common = { title: v.title, caption: v.caption || '' }
  const media = { src: null, duration: v.duration_sec }
  // Une émission de podcast naît d'un formulaire de Mes réseaux, pas d'une connexion pendant le parcours.
  const enabled = PLATFORMS.filter(p => st.platforms[p] && isOAuth(p))

  return (
    <div className="col" style={{ gap: 16 }}>
      <Steps step={2} />
      <div className="col" style={{ gap: 6 }}>
        <h1>{t('Où publier ?')}</h1>
        <p className="muted">{t('Connectez le compte où la vidéo doit partir. La connexion se fait chez TikTok, Google ou Instagram, puis vous revenez ici.')}</p>
      </div>
      <div className="card row-nw" style={{ gap: 12 }}>
        <span className="pc-thumb" aria-hidden="true"><Icon name="video" /></span>
        <span className="col small" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong ellipsis">{v.title}</span>
          <span className="muted">{t('Vidéo reçue')} · {fmtSize(v.video_size)}</span>
        </span>
      </div>
      <div className="col" style={{ gap: 10 }}>
        {enabled.map(p => {
          const list = st.accounts.filter(a => a.platform === p)
          return (
            <div key={p} className="col" style={{ gap: 8 }}>
              {list.map(a => (
                <label key={keyOf(a)} className="card row-nw pc-acc">
                  <input type="checkbox" checked={picked.includes(keyOf(a))} disabled={!a.can_publish || busy}
                         onChange={e => setPicked(cur => e.target.checked ? [...cur, keyOf(a)] : cur.filter(k => k !== keyOf(a)))} />
                  <Avatar src={a.avatar_url} name={a.name} platform={a.platform} />
                  <span className="col" style={{ gap: 0, minWidth: 0, flex: 1 }}>
                    <b className="ellipsis">{a.name || PLATFORM_LABEL[p]}</b>
                    <span className="small muted">{a.can_publish ? PLATFORM_LABEL[p] : t('Publication impossible pour le moment')}</span>
                  </span>
                </label>
              ))}
              <button type="button" className="card row-nw" style={{ gap: 12, textAlign: 'left' }} onClick={() => connect(p)} disabled={busy}
                      aria-label={list.length ? t('Ajouter un autre compte {plateforme}', { plateforme: PLATFORM_LABEL[p] }) : t('Connecter {plateforme}', { plateforme: PLATFORM_LABEL[p] })}>
                <PlatformLogo platform={p} size={32} />
                <span className="col" style={{ gap: 0, flex: 1, minWidth: 0 }}>
                  <b>{PLATFORM_LABEL[p]}</b>
                  <span className="small muted">{t(hint(p))}</span>
                </span>
                <span className="small strong" style={{ color: 'var(--primary)' }}>{list.length ? t('Ajouter') : t('Connecter')}</span>
              </button>
            </div>
          )
        })}
      </div>
      {chosen.map(a => {
        // Panneau du parcours (TikTok, YouTube), sinon rien : registre du Composer.
        const Panel = COMPOSER[a.platform].journey?.Panel
        return Panel ? <Panel key={keyOf(a)} account={a} o={optOf(a)} ci={creators[keyOf(a)]} busy={busy} set={p => set(a, p)} media={media} common={common} /> : null
      })}
      {chosen.length > 0 && <DateParts label={t('Jour et heure de publication')} value={at} onChange={setAt} disabled={busy} />}
      {err && <Msg kind="err">{err}</Msg>}
      <button type="button" className="btn btn-primary btn-lg btn-block" disabled={busy || problems.length > 0} onClick={plan}>
        {busy ? <><span className="spin" aria-hidden="true" />{t('Programmation…')}</> : t('Planifier')}
      </button>
      {problems.length > 0 && <p className="tiny muted" style={{ textAlign: 'center' }}>{t('Il manque : {items}.', { items: problems.join(', ') })}</p>}
      {PLATFORM_IDS.map(p => {
        // Conditions à accepter (TikTok : Music Usage Confirmation).
        const legal = COMPOSER[p].legal
        return legal && chosen.some(a => a.platform === p) ? <p key={p} className="tiny muted" style={{ margin: 0 }}><legal.Note branded={false} /></p> : null
      })}
    </div>
  )
}

// ------------------------------------------------- 3. Planning et compte ---

function Countdown({ st, skew, onExpired }: { st: JourneyState; skew: number; onExpired: () => void }) {
  const now = useNow()
  const left = remaining(st.expires_at, now, skew)
  useEffect(() => { if (left.known && left.expired) onExpired() }, [left.expired, left.known]) // eslint-disable-line react-hooks/exhaustive-deps -- seul le passage à « temps écoulé » relance ; onExpired, recréée par le parent, est lue à ce moment
  const minutes = minutesLeft(left.ms, st.window_minutes)
  return (
    <div className={`pc-banner${urgency(left.ms) === 'urgent' ? ' urgent' : ''}`}>
      <span className="pc-clock" role="timer" aria-label={t('Temps restant : {t}', { t: left.label })}><Icon name="clock" size={18} />{left.label}</span>
      <span>{minutes > 1
        ? t('Votre vidéo est prête. Il vous reste {n} minutes pour finaliser votre inscription et connecter un Google Drive.', { n: minutes })
        : t('Votre vidéo est prête. Il vous reste moins d’une minute pour finaliser votre inscription et connecter un Google Drive.')}</span>
    </div>
  )
}

function PlanningStep({ st, video: v, skew, onState, reload, onExpired, onRestart }: {
  st: JourneyState; video: JourneyVideo; skew: number; onState: (s: JourneyState) => void; reload: () => Promise<void>; onExpired: () => void; onRestart: () => void
}) {
  const when = v.targets[0]?.scheduled_at || st.planned_at
  return (
    <div className="col" style={{ gap: 18 }}>
      <Countdown st={st} skew={skew} onExpired={onExpired} />
      <section className="col" style={{ gap: 10 }} aria-label={t('Votre planning')}>
        <h1 style={{ fontSize: 28 }}>{t('Votre planning')}</h1>
        {when && <span className="small strong muted">{cap(relDay(when))}</span>}
        <div className="card row-nw" style={{ gap: 12, alignItems: 'flex-start' }}>
          <span className="pc-thumb" aria-hidden="true"><Icon name="video" /></span>
          <div className="col" style={{ gap: 4, minWidth: 0, flex: 1 }}>
            <span className="strong ellipsis">{v.title}</span>
            {when && <span className="small">{fmtDateTime(when)}</span>}
            <span className="row" style={{ gap: 6 }}>
              {v.targets.map(tg => <span key={`${tg.platform}:${tg.account_id}`} className="chip chip-sm"><PlatformLogo platform={tg.platform} size={14} />{tg.account_name || PLATFORM_LABEL[tg.platform]}</span>)}
            </span>
            <span className="small muted">{t('Programmée. Elle partira à l’heure prévue, une fois votre inscription finalisée.')}</span>
          </div>
        </div>
      </section>
      <Finalise st={st} onState={onState} reload={reload} />
      <button type="button" className="btn btn-ghost btn-sm" style={{ alignSelf: 'center' }}
              onClick={async () => {
                if (await confirmDialog({ message: t('Tout effacer (vidéo, publication et comptes connectés) et recommencer ?'),
                                          confirmLabel: t('Tout effacer'), danger: true })) onRestart()
              }}>
        {t('Tout effacer et recommencer')}
      </button>
    </div>
  )
}

export function Finalise({ st, onState, reload }: { st: JourneyState; onState: (s: JourneyState) => void; reload: () => Promise<void> }) {
  const { googleClientId } = useSession()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [id, setId] = useState<Identity | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const needAccount = st.missing.includes('account')
  const needIdentity = st.missing.includes('identity')
  const tooYoung = st.missing.includes('age')
  const step = needAccount ? 1 : needIdentity || tooYoung ? 2 : 3
  useEffect(() => { if (step === 2 && !id) getIdentity().then(setId).catch(e => setErr((e as Error).message)) }, [step, id])

  const claim = async (e: FormEvent) => {
    e.preventDefault(); setErr('')
    if (password.length < 8) { setErr(t('Mot de passe trop court : 8 caractères minimum.')); return }
    setBusy(true)
    try { onState(await claimJourneyAccount(email.trim(), password)) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const drive = async () => {
    setErr(''); setBusy(true)
    try { const { authorize_url } = await startDriveOAuth(null); window.location.assign(authorize_url) }
    catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  const labels = ['Votre compte', 'Vos informations', 'Google Drive']
  return (
    <section className="card col" style={{ gap: 14 }} aria-label={t('Finaliser l’inscription')}>
      <h2 style={{ margin: 0 }}>{t('Finaliser l’inscription')}</h2>
      <ol className="pc-final">
        {labels.map((l, i) => <li key={l} className={i + 1 < step ? 'done' : i + 1 === step ? 'on' : ''} aria-current={i + 1 === step ? 'step' : undefined}>
          {i + 1 < step && <Icon name="check" size={14} />}{t(l)}</li>)}
      </ol>
      {err && <Msg kind="err">{err}</Msg>}
      {step === 1 && (
        <>
          {googleClientId && (
            <>
              <GoogleButton clientId={googleClientId} text="signup_with" onCredential={async c => { onState(await claimJourneyGoogle(c)) }} />
              <div className="divider">{t('ou avec votre e-mail')}</div>
            </>
          )}
          <form className="col" style={{ gap: 12 }} onSubmit={claim}>
            <label className="field" htmlFor="pc-email">{t('E-mail')}
              <input id="pc-email" className="input" type="email" value={email} required onChange={e => setEmail(e.target.value)}
                     autoComplete="email" inputMode="email" autoCapitalize="none" spellCheck={false} placeholder={t('vous@exemple.fr')} />
            </label>
            <div className="field">
              <label htmlFor="pc-password">{t('Mot de passe')}</label>
              <PasswordInput id="pc-password" value={password} onChange={setPassword} autoComplete="new-password" minLength={8} />
            </div>
            <button className="btn btn-primary btn-block" disabled={busy || !email.trim() || !password}>{t('Créer mon compte')}</button>
          </form>
        </>
      )}
      {step === 2 && tooYoung && <Msg kind="err">{t('Chapote CM est réservé aux {n} ans et plus : l’inscription ne peut pas être finalisée.', { n: id?.min_age ?? 15 })}</Msg>}
      {step === 2 && !tooYoung && (id ? <IdentityStep id={id} onDone={() => { reload() }} cta={t('Continuer : connecter Google Drive')}
                                                       intro={t('Trois informations, puis Google Drive.')} /> : <Loading />)}
      {step === 3 && (
        <>
          {st.email && <p className="small muted" style={{ margin: 0 }}>{t('Compte : {email}', { email: st.email })}</p>}
          <p className="small" style={{ margin: 0 }}>{t('Vos vidéos sont rangées dans votre Google Drive, dans un dossier « cm.chapote.fr ». Chapote ne voit que ce dossier.')}</p>
          <button type="button" className="btn btn-primary btn-lg btn-block" disabled={busy} onClick={drive}><Icon name="layers" size={18} />{t('Connecter Google Drive')}</button>
        </>
      )}
    </section>
  )
}

function Expired({ onRestart }: { onRestart: () => void }) {
  return (
    <JourneyFrame>
      <div className="pc-banner expired" role="status"><Icon name="clock" size={18} />{t('Le temps est écoulé')}</div>
      <h1>{t('Votre inscription n’a pas été finalisée à temps')}</h1>
      <p className="muted">{t('La vidéo, la publication programmée et les comptes connectés ont été effacés. Rien n’a été publié.')}</p>
      <button type="button" className="btn btn-primary btn-lg btn-block" onClick={onRestart}>{t('Recommencer')}</button>
    </JourneyFrame>
  )
}
