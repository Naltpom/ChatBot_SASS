// Parcours « discussion » (cm/src/parcours.ts ; docs/CM.md « Parcours d'inscription ») : une conversation guidée,
// surtout scriptée, qui fait publier une vraie vidéo de test avant de créer le compte.
// Ordre : pour qui, combien de comptes, quelles plateformes, la place dans Google Drive (tailles, limites des
// plateformes, estimation : parcours-estimate.ts ; « Me prévenir » de l'offre au Go), la vidéo de test (zone
// temporaire, comme « planifier »), la légende (écrite par la personne : orthographe seulement ; ou proposée par
// l'IA de l'assistant de cm), UN compte connecté (vraie connexion, retour ici), « dans 3 minutes » (heure décidée
// par le serveur) avec le compte à rebours, de petites questions pendant l'attente (couleur, clair / sombre,
// notifications, les trois écrans), le lien vers la publication, le commentaire guetté (lecture habituelle des
// commentaires), puis la finalisation de « planifier » (compte, identité, Drive) avec ses 15 minutes.
// Ce qui s'affiche se déduit des réponses (gardées sur le compte provisoire) et de l'état du serveur
// (parcours-discussion.ts) : la conversation survit à la connexion chez la plateforme et au rechargement.
// Accessibilité : journal `role="log"` (nouvelles bulles annoncées), puces = vrais boutons, focus posé sur la
// réponse attendue, défilement automatique, utilisable à 390 px.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Navigate } from 'react-router-dom'
import {
  ApiError, creatorInfo, PLATFORM_LABEL, PLATFORMS, putPart, startOAuth, type CreatorInfo, type Platform,
} from '../../api'
import {
  abandonJourney, captionHelp, createJourneyVideo, finaliseJourney, getDiscussion, getTestComments, saveDiscussionChat,
  scheduleJourney, setPlanNotify, startJourney, updateJourneyVideo, type DiscussionState, type JourneyState, type TestComments,
} from '../../api/parcours'
import { getNotifSettings, patchNotifSettings } from '../../api/notifications'
import { confirmDialog } from '../../components/confirm'
import { Icon, Loading, Msg } from '../../components/ui'
import { PlatformLogo } from '../../components/PlatformLogo'
import { apiOptions, defaults, type Opts } from '../Composer'
import { COMPOSER } from '../../composer/platforms'
import { fmtDuration, fmtSize } from '../../format'
import { locale, t } from '../../i18n'
import { CM_PLATFORMS } from '../../platforms'
import { isOAuth } from '../../core/platforms.ts'
import { PALETTES, THEMES, setAppearance } from '../../palette'
import { JOURNEY_PATHS } from '../../parcours'
import {
  clearLocal, driveGb, isPast, loadLocal, mergeAnswers, nextStep, notifPrefs, offerPlan, parseTags, saveLocal, withTags,
  type Answers, type NotifTypeLite, type Step,
} from '../../parcours-discussion'
import {
  DEFAULT_SECONDS, driveFit, estimate, GB, measuredRate, platformFit, sizeRange, typicalSeconds, type PlatformLimits,
} from '../../parcours-estimate'
import { clearExpired, clockSkew, expiredJourney, markExpired, minutesLeft, remaining, urgency } from '../../parcours-logic'
import { useSession } from '../../session'
import { useChangedOrMount } from '../../hooks'
import { Finalise } from './Planifier'
import { discussionWelcome, JourneyFrame, openPlanning, useNoIndex } from './shared'
import '../../discussion.css'

const WHO = { own: 'Mes propres comptes', others: 'Ceux d’autres personnes', both: 'Les deux' } as const
const COUNT = { '1': 'Un seul', '2-5': '2 à 5', '6-20': '6 à 20', '20+': 'Plus de 20' } as const
const DRIVE = { '0': 'Rien pour l’instant', '5': 'Environ 5 Go', '15': 'Environ 15 Go', '100': '100 Go ou plus', unsure: 'Je ne sais pas' } as const
const PER_TIME = [5, 10, 30, 100]
const TYPICAL = { yes: 'Oui, c’est typique', longer: 'Mes vidéos sont plus longues', shorter: 'Plutôt plus courtes' } as const
const CAPTION = { own: 'Oui, je l’écris', help: 'Non, aidez-moi' } as const
const NOTIF = { all: 'Tout', important: 'Seulement l’important', minimum: 'Le strict minimum', skip: 'Plus tard' } as const
/** Nom de la plateforme dans les limites de vidéo (registre du site). */
const limitName = (p: Platform) => CM_PLATFORMS[p].limitName
const POLL_MS = 5000
const COMMENT_POLL_MS = 20_000
const keyOf = (a: { platform: string; id: number }) => `${a.platform}:${a.id}`
const reducedMotion = () => typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
const gbText = (gb: number) => t('{n} Go', { n: gb.toLocaleString(locale(), { maximumFractionDigits: 1 }) })
/** Taille lisible : « 1 Go », « 300 Mo » (fmtSize écrit « 1.0 Go »). */
const sizeText = (b: number) => (b >= GB ? gbText(Math.round((b / GB) * 10) / 10) : fmtSize(b))
const durText = (sec: number) => (sec >= 60 ? t('{n} min', { n: Math.round(sec / 60) }) : t('{n} s', { n: sec }))

function useNow(every = 1000, on = true) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    const h = window.setInterval(() => setNow(Date.now()), every)
    return () => window.clearInterval(h)
  }, [every, on])
  return now
}

type Item = { id: string; from: 'bot' | 'me'; body: ReactNode }

export default function Discussion() {
  useNoIndex()
  const { me, launch, ready, refresh } = useSession()
  const provisional = launch?.access === 'provisional'
  const [st, setSt] = useState<DiscussionState | null>(null)
  const [answers, setAnswers] = useState<Answers>(() => loadLocal())
  const [skew, setSkew] = useState(0)
  const [loading, setLoading] = useState(true)
  const [starting, setStarting] = useState(false)
  const [expired, setExpired] = useState(() => expiredJourney() === 'discussion')
  const [err, setErr] = useState('')
  const answersRef = useRef(answers)
  useLayoutEffect(() => { answersRef.current = answers })

  const load = useCallback(() => getDiscussion()
    .then(async s => {
      if (!s.missing.length && (await finaliseJourney()).finalised) { clearLocal(); openPlanning(discussionWelcome()); return }
      setSt(s); setSkew(clockSkew(s.now, Date.now()))
      setAnswers(cur => { const next = mergeAnswers(s.chat?.answers, cur); saveLocal(next); return next })
      setErr('')
    })
    .catch(e => {
      const ae = e as ApiError
      // Temps écoulé : 410 tant que le ménage n'est pas passé, puis 401 (compte effacé, session avec lui).
      if (ae.status === 410) { markExpired('discussion'); setExpired(true) }
      else if (ae.status === 401) setSt(cur => { if (cur?.window_started_at) { markExpired('discussion'); setExpired(true) } return null })
      else setErr(ae.message)
    })
    .finally(() => { setLoading(false) }), [])
  const fetches = provisional && !expired
  const wipes = !provisional && !starting
  const entryChanged = useChangedOrMount(ready, provisional, expired, load)
  if (entryChanged && ready && !fetches) { if (wipes) setAnswers({}); setLoading(false) }
  useEffect(() => {
    if (!ready) return
    if (fetches) load()
    else if (wipes) clearLocal()
  }, [ready, provisional, expired, load]) // eslint-disable-line react-hooks/exhaustive-deps -- wipes lu à ce moment : le départ du parcours, ou son échec, ne relance pas l'effacement des réponses

  const v = st?.video
  const view = {
    uploaded: !!v && v.received_bytes >= v.video_size, accounts: st?.accounts.length ?? 0,
    scheduled: !!v?.scheduled || !!st?.test, status: st?.test?.status ?? null,
  }
  const step: Step = provisional || starting ? nextStep(answers, view) : 'who'
  const scheduledPhase = view.scheduled && !['PUBLISHED', 'FAILED', 'INBOX', 'CANCELLED'].includes(view.status || '')

  // Envoi de la publication de test : l'état est relu toutes les 5 s pendant l'attente.
  useEffect(() => {
    if (!scheduledPhase || !provisional) return
    const h = window.setInterval(() => { load() }, POLL_MS)
    return () => window.clearInterval(h)
  }, [scheduledPhase, provisional, load])

  /** Une réponse : gardée dans l'onglet et sur le compte provisoire (créé à la toute première réponse). */
  const answer = useCallback(async (patch: Partial<Answers>) => {
    const next = { ...answersRef.current, ...patch }
    answersRef.current = next
    setAnswers(next); saveLocal(next); setErr('')
    const at = nextStep(next, view)
    if (!provisional) {
      setStarting(true)
      try {
        const r = await startJourney('discussion')
        if (r.redirect) { window.location.assign(r.redirect); return }
        if (r.journey && r.journey !== 'discussion') { window.location.assign(JOURNEY_PATHS[r.journey]); return }
        await saveDiscussionChat(at, next).catch(() => { /* gardé dans l'onglet */ })
        await refresh()
      } catch (e) { setErr((e as Error).message); setStarting(false) }
      return
    }
    await saveDiscussionChat(at, next).catch(() => { /* gardé dans l'onglet, renvoyé à la réponse suivante */ })
  }, [provisional, refresh, view.uploaded, view.accounts, view.scheduled, view.status]) // eslint-disable-line react-hooks/exhaustive-deps -- view suivi champ par champ (objet neuf à chaque rendu) : answer garde son identité tant que ces valeurs ne changent pas

  const restart = async () => {
    if (!await confirmDialog({ message: t('Tout effacer (vidéo, publication et comptes connectés) et recommencer ? La vidéo déjà publiée reste sur votre compte.'), confirmLabel: t('Tout effacer'), danger: true })) return
    await abandonJourney().catch(() => { /* déjà effacé */ })
    clearLocal(); clearExpired()
    setAnswers({}); setSt(null); setExpired(false); setStarting(false)
    await refresh()
  }

  if (ready && me && launch && !provisional) return <Navigate to="/planning" replace />
  if (provisional && launch?.journey && launch.journey !== 'discussion') return <Navigate to={JOURNEY_PATHS[launch.journey]} replace />
  if (expired) return <Expired onRestart={async () => { clearExpired(); clearLocal(); setAnswers({}); setExpired(false); await refresh() }} />
  if (!ready || loading || (provisional && !st && !starting)) {
    return <JourneyFrame aside={ASIDE()}>{err ? <Msg kind="err">{err}</Msg> : <Loading />}</JourneyFrame>
  }
  return (
    <JourneyFrame aside={ASIDE()}>
      <Chat st={st} answers={answers} step={step} skew={skew} busy={starting && !provisional} answer={answer} reload={load}
            setSt={setSt} err={err} setErr={setErr} />
      {provisional && step !== 'who' && (
        <div className="dc-foot">
          <button type="button" className="btn btn-ghost btn-sm" onClick={restart}>{t('Tout effacer et recommencer')}</button>
        </div>
      )}
    </JourneyFrame>
  )
}

const ASIDE = () => t('Une petite conversation, une vraie vidéo publiée sur votre compte, et votre compte Chapote est prêt.')

// ----------------------------------------------------------------- le fil ---

interface ChatProps {
  st: DiscussionState | null; answers: Answers; step: Step; skew: number; busy: boolean
  answer: (p: Partial<Answers>) => Promise<void>; reload: () => Promise<void>
  setSt: (f: (s: DiscussionState | null) => DiscussionState | null) => void; err: string; setErr: (e: string) => void
}

function Chat({ st, answers: a, step, skew, busy, answer, reload, setSt, err, setErr }: ChatProps) {
  const [comments, setComments] = useState<TestComments | null>(null)
  const items = useScript(st, a, step, skew, comments)
  // Révélation des bulles du robot une à une, avec « en train d'écrire » ; tout ce qui existait au chargement est
  // affiché d'un coup.
  const [seen, setSeen] = useState(() => new Set(items.map(i => i.id)))
  let shown = 0
  for (const it of items) {
    if (it.from !== 'me' && !seen.has(it.id)) break
    shown++
  }
  const typing = shown < items.length
  const pendingId = typing ? items[shown].id : null
  useEffect(() => {
    if (!pendingId) return
    const h = window.setTimeout(() => setSeen(cur => new Set(cur).add(pendingId)), reducedMotion() ? 120 : 650)
    return () => window.clearTimeout(h)
  }, [pendingId])

  const end = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const lastFocused = useRef<Step | null>(step)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end', behavior: reducedMotion() ? 'auto' : 'smooth' }) }, [shown, typing, step])
  useEffect(() => {
    if (typing || lastFocused.current === step) return
    lastFocused.current = step
    panel.current?.querySelector<HTMLElement>('button:not(:disabled), input, textarea, a[href]')?.focus({ preventScroll: true })
  }, [typing, step])

  return (
    <div className="auth-form dc">
      <h1 className="sr-only">{t('Votre première publication avec Chapote')}</h1>
      <div className="dc-log" role="log" aria-live="polite" aria-relevant="additions" aria-label={t('Conversation')}>
        {items.slice(0, shown).map((it, i) => (
          <div key={it.id} className={`dc-row ${it.from}`}>
            {it.from === 'bot' && <span className={`dc-avatar${items[i + 1]?.from === 'bot' && i + 1 < shown ? ' ghost' : ''}`} aria-hidden="true">C</span>}
            <div className={`dc-bubble${typeof it.body === 'string' ? '' : ' wide'}`}>
              {it.from === 'bot' && <span className="sr-only">{t('Chapote :')} </span>}
              {it.from === 'me' && <span className="sr-only">{t('Vous :')} </span>}
              {typeof it.body === 'string' ? <p>{it.body}</p> : it.body}
            </div>
          </div>
        ))}
      </div>
      {typing && (
        <div className="dc-row bot" aria-hidden="true">
          <span className="dc-avatar">C</span>
          <div className="dc-bubble dc-typing"><span /><span /><span /></div>
        </div>
      )}
      {!typing && (
        <div ref={panel} className="dc-actions">
          {err && <Msg kind="err">{err}</Msg>}
          <Action st={st} a={a} step={step} skew={skew} busy={busy} answer={answer} reload={reload} setSt={setSt}
                  setErr={setErr} comments={comments} setComments={setComments} />
        </div>
      )}
      <div ref={end} />
    </div>
  )
}

/** Les bulles de la conversation jusqu'à l'étape en cours, déduites des réponses et de l'état du serveur. */
function useScript(st: DiscussionState | null, a: Answers, step: Step, skew: number, comments: TestComments | null): Item[] {
  const now = useNow(1000, !!st?.test && !st.test.sent)
  return useMemo(() => {
    const out: Item[] = []
    const bot = (id: string, body: ReactNode) => out.push({ id, from: 'bot', body })
    const me = (id: string, body: ReactNode) => out.push({ id, from: 'me', body })
    const past = (s: Step) => isPast(s, step)
    const limits = st?.platform_limits
    const v = st?.video

    bot('hello', t('Bonjour ! Je suis l’assistant de Chapote. En quelques minutes, on publie ensemble une vraie vidéo sur votre compte, et vous verrez comment tout fonctionne.'))
    bot('who', t('Pour commencer : c’est pour vos propres comptes, ou pour gérer ceux d’autres personnes (agence, community manager) ?'))
    if (!past('who') || !a.who) return out
    me('who-a', t(WHO[a.who]))
    bot('count', a.who === 'own' ? t('Parfait. Combien de comptes connecteriez-vous, à peu près ?')
      : t('Très bien : Chapote range les comptes de chaque client dans son groupe. Combien de comptes connecteriez-vous, à peu près ?'))
    if (!past('count') || !a.count) return out
    me('count-a', t(COUNT[a.count]))
    if (a.count === '6-20' || a.count === '20+') bot('count-r', t('Bon à savoir : avec beaucoup de comptes, vous aurez des filtres, la recherche et des actions en lot.'))
    bot('platforms', t('Sur quelles plateformes publiez-vous ? Choisissez-en une ou plusieurs.'))
    if (!past('platforms')) return out
    me('platforms-a', (a.platforms || []).map(p => PLATFORM_LABEL[p]).join(', '))
    bot('drive', t('Chapote range vos vidéos programmées dans votre propre Google Drive, pas sur ses serveurs. Combien de place pourriez-vous y laisser libre pour elles ?'))
    if (!past('drive') || !a.drive) return out
    me('drive-a', t(DRIVE[a.drive]))
    if (offerPlan(a.drive)) bot('plan', <PlanOffer initial={!!st?.plan_notify} />)
    if (limits) bot('sizes', <Sizes limits={limits} platforms={a.platforms || []} />)
    bot('per_time', t('Combien de vidéos aimeriez-vous avoir programmées en même temps, environ ?'))
    if (!past('per_time') || !a.per_time) return out
    me('per_time-a', t('Environ {n}', { n: a.per_time }))
    const free = driveGb(a.drive)
    const first = estimate(a.per_time)
    bot('estimate', <Estimate n={a.per_time} gb={first.gb} free={free} note={t('pour des vidéos d’environ {s} secondes en 1080p', { s: DEFAULT_SECONDS })} />)
    bot('video', t('Faisons un essai pour de vrai. Choisissez une vidéo courte, sur votre téléphone ou votre ordinateur.'))
    if (!past('video')) return out
    const size = v?.video_size ?? 0
    const seconds = a.video_seconds ?? v?.duration_sec ?? null
    me('video-a', <span className="row-nw" style={{ gap: 8 }}><Icon name="video" size={16} />{v?.file_name || t('Vidéo')} · {fmtSize(size)}{seconds ? ` · ${fmtDuration(seconds)}` : ''}</span>)
    bot('typical', t('Bien reçue : {size}{duration}. C’est typique de ce que vous publiez ?', { size: fmtSize(size), duration: seconds ? `, ${fmtDuration(seconds)}` : '' }))
    if (!past('typical') || !a.typical) return out
    me('typical-a', t(TYPICAL[a.typical]))
    const adjusted = estimate(a.per_time, typicalSeconds(seconds, a.typical), measuredRate(size, seconds))
    const fit = limits && size ? platformFit(limits, size, seconds) : null
    // Plateformes dont l'API donne les limites seulement (fit[p] absent : rien à signaler).
    const over = (a.platforms || []).flatMap(p => { const f = fit?.[p]; return f && f !== 'ok' ? [{ p, f }] : [] })
    bot('adjusted', (
      <>
        <p>{t('Merci. D’après votre vidéo, avec environ {n} vidéos à la fois, comptez plutôt {size}.', { n: a.per_time, size: gbText(adjusted.gb) })}</p>
        {limits && over.map(({ p, f }) => <p key={p}>{overText(p, f, limits)}</p>)}
      </>
    ))
    bot('caption', t('Avez-vous déjà une idée de titre, de légende et de hashtags ?'))
    if (!past('caption') || !a.caption) return out
    me('caption-a', t(CAPTION[a.caption]))
    bot('caption_edit', a.caption === 'own'
      ? t('Écrivez-les ici. Si vous voulez, je corrige seulement l’orthographe, sans toucher à vos mots.')
      : t('Dites-moi en quelques mots de quoi parle la vidéo : je vous propose un titre, une légende et des hashtags, que vous pourrez modifier.'))
    if (!past('caption_edit')) return out
    me('caption_edit-a', <><p className="strong">{v?.title}</p>{v?.caption && <p style={{ whiteSpace: 'pre-line' }}>{v.caption}</p>}</>)
    bot('connect', t('Sur quelle plateforme faisons-nous l’essai ? Connectez un compte : la connexion se fait chez la plateforme, puis vous revenez ici, au même endroit de la conversation.'))
    const acc = st?.accounts.find(x => x.platform === st?.test?.platform && x.id === st?.test?.account_id)
      || st?.accounts.find(x => x.platform === a.test_platform) || st?.accounts[0]
    if (!st || !acc) return out
    me('connect-a', PLATFORM_LABEL[acc.platform])
    bot('connected', t('Compte connecté : {name} ({platform}).', { name: acc.name || PLATFORM_LABEL[acc.platform], platform: PLATFORM_LABEL[acc.platform] }))
    bot('schedule', t('Je vous propose de la publier dans {n} minutes, pour que vous voyiez ce qui se passe sur votre compte. Vous pourrez la supprimer ensuite.', { n: st.test_lead_minutes }))
    if (!past('schedule')) return out
    me('schedule-a', t('D’accord, dans {n} minutes', { n: st.test_lead_minutes }))
    const test = st.test
    bot('countdown', <TestClock st={st} now={now} skew={skew} />)
    const ended = !!test && ['PUBLISHED', 'FAILED', 'INBOX', 'CANCELLED'].includes(test.status)
    // Petites questions de l'attente (celles déjà répondues restent affichées, même après la mise en ligne).
    const askedWait = !ended || a.palette
    if (askedWait) bot('wait', t('En attendant, quelques petites questions. Quelle couleur préférez-vous pour l’application ?'))
    if (a.palette) {
      me('palette-a', t(PALETTES.find(p => p.id === a.palette)?.label || 'Orange'))
      if (a.theme || !ended) bot('theme', t('Et plutôt clair, sombre, ou selon votre appareil ?'))
    }
    if (a.theme) {
      me('theme-a', t(THEMES.find(x => x.id === a.theme)?.label || 'Automatique'))
      if (a.notif || !ended) bot('notif', t('Les notifications : vous préférez tout recevoir, ou seulement l’important ? Vous pourrez changer d’avis dans les Réglages.'))
    }
    if (a.notif) {
      me('notif-a', t(NOTIF[a.notif]))
      if (a.tour_done || !ended) bot('tour', <Tour />)
    }
    if (a.tour_done) {
      me('tour-a', t('Compris'))
      if (!ended) bot('waiting', t('Merci ! Je vous préviens ici dès que la vidéo part.'))
    }
    if (!ended) return out
    if (test.status === 'PUBLISHED') {
      bot('published', (
        <>
          <p>{t('C’est en ligne ! Votre vidéo est publiée sur {account}.', { account: acc?.name || PLATFORM_LABEL[test.platform] })}</p>
          {test.url && <p><a href={test.url} target="_blank" rel="noreferrer" className="strong">{t('Voir la publication')} <Icon name="external" size={14} /></a></p>}
          <p className="small muted">{t('Vous pourrez la supprimer quand vous voulez, directement sur {platform}.', { platform: PLATFORM_LABEL[test.platform] })}</p>
        </>
      ))
      if (a.comment === 'unsupported' || comments?.state === 'unsupported') {
        bot('comment-u', t('{platform} ne donne pas encore les commentaires à Chapote : on passe à la suite.', { platform: PLATFORM_LABEL[test.platform] }))
      } else if (a.comment || comments?.state === 'ready') {
        bot('comment', t('Allez écrire un commentaire sous votre vidéo, depuis votre compte : je le guette ici quelques minutes.'))
      }
      if (a.comment === 'seen') {
        bot('comment-seen', (
          <>
            <p>{a.comment_mine ? t('Tiens, j’ai reçu un commentaire… c’est vous !') : t('Tiens, un premier commentaire vient d’arriver :')}</p>
            <blockquote className="dc-quote">{a.comment_text}{a.comment_author ? <span className="small muted"> · {a.comment_author}</span> : null}</blockquote>
            <p>{t('Vous retrouverez tous vos commentaires dans Commentaires, pour y répondre au même endroit.')}</p>
          </>
        ))
      }
      if (a.comment === 'none') bot('comment-none', t('Pas encore de commentaire : il apparaîtra dans Commentaires. On passe à la suite.'))
      if (a.comment === 'skipped') me('comment-skip', t('Passer'))
    } else if (test.status === 'INBOX') {
      bot('inbox', t('Votre vidéo vous attend dans l’app TikTok : ouvrez-la pour terminer la publication.'))
    } else if (test.status === 'FAILED') {
      bot('failed', t('La publication n’est pas partie : {error} Pas d’inquiétude : terminez votre inscription, vous pourrez réessayer depuis votre planning.', { error: test.error || '' }))
    }
    if (step !== 'finalise') return out
    bot('finalise', t('Dernière étape : créez votre compte pour garder tout ça. Votre vidéo de test partira dans votre Google Drive.'))
    return out
  }, [st, a, step, skew, comments, now])
}

function overText(p: Platform, fit: string, limits: PlatformLimits): string {
  const l = limits[p]
  if (!l) return ''
  if (fit === 'too_big') return t('Attention : elle dépasse la limite de {platform} ({size} au plus).', { platform: limitName(p), size: sizeText(l.max_bytes) })
  if (fit === 'too_long') return t('Attention : elle est trop longue pour {platform} ({d} au plus).', { platform: limitName(p), d: durText(l.max_duration_sec) })
  return t('Attention : elle est trop courte pour {platform} ({d} au moins).', { platform: limitName(p), d: durText(l.min_duration_sec) })
}

function Sizes({ limits, platforms }: { limits: PlatformLimits; platforms: Platform[] }) {
  const r = sizeRange(DEFAULT_SECONDS)
  const order = [...platforms, ...PLATFORMS.filter(p => !platforms.includes(p))].filter(p => limits[p])
  return (
    <>
      <p>{t('Pour vous donner une idée : une vidéo de {s} secondes pèse entre {low} et {high} selon sa qualité (du 720p à la 4K).', { s: DEFAULT_SECONDS, low: fmtSize(r.low), high: fmtSize(r.high) })}</p>
      <p>{t('Les limites de chaque plateforme :')}</p>
      <ul className="dc-limits">
        {order.map(p => {
          const l = limits[p]
          if (!l) return null
          return (
            <li key={p}><PlatformLogo platform={p} size={16} />
              <span>{l.min_duration_sec
                ? t('{platform} : {size}, de {min} à {max}', { platform: limitName(p), size: sizeText(l.max_bytes), min: durText(l.min_duration_sec), max: durText(l.max_duration_sec) })
                : t('{platform} : {size} et {max} au plus', { platform: limitName(p), size: sizeText(l.max_bytes), max: durText(l.max_duration_sec) })}</span>
            </li>
          )
        })}
      </ul>
      <p>{t('Au-delà de la limite d’une plateforme, la vidéo ne peut pas y partir telle quelle : Chapote vous le dit avant de programmer.')}</p>
    </>
  )
}

function Estimate({ n, gb, free, note }: { n: number; gb: number; free: number | null; note: string }) {
  const fit = driveFit(free, gb)
  return (
    <>
      <p>{t('Avec environ {n} vidéos programmées en même temps, il vous faut à peu près {size} dans votre Drive ({note}).', { n, size: gbText(gb), note })}</p>
      <p className="small">{t('C’est une estimation : tout dépend de l’encodage de vos vidéos. Elle deviendra plus précise au fil de vos publications.')}</p>
      {fit === 'ok' && free != null && <p>{t('Vos {free} suffisent largement.', { free: gbText(free) })}</p>}
      {fit === 'tight' && free != null && <p>{t('C’est un peu juste avec {free} : pensez à faire un peu de place.', { free: gbText(free) })}</p>}
      {(fit === 'none' || fit === 'unknown') && <p>{t('Et Chapote vous prévient quand votre Drive se remplit.')}</p>}
    </>
  )
}

/** « Bientôt » : l'offre de stockage au Go. Rien à payer, juste « Me prévenir » (enregistré sur le compte). */
function PlanOffer({ initial }: { initial: boolean }) {
  const [on, setOn] = useState(initial)
  const [busy, setBusy] = useState(false)
  const toggle = async (next: boolean) => {
    setOn(next); setBusy(true)
    try { await setPlanNotify(next) } catch { setOn(!next) } finally { setBusy(false) }
  }
  return (
    <>
      <p>{t('Pas de souci. Bientôt, une offre de stockage au Go vous évitera d’y penser : vos vidéos programmées seront gardées pour vous.')}</p>
      <label className="dc-switch" style={{ marginTop: 8 }}>
        <span className="strong">{t('Me prévenir quand elle sera prête')}</span>
        <input type="checkbox" role="switch" checked={on} disabled={busy} onChange={e => toggle(e.target.checked)} />
      </label>
      <p className="tiny muted" style={{ marginTop: 4 }}>{t('Aucun paiement, aucun engagement.')}</p>
    </>
  )
}

function Tour() {
  const screens: [string, string, 'calendar' | 'users' | 'comment'][] = [
    ['Planning', 'Vos publications à venir, jour par jour, sur tous vos comptes.', 'calendar'],
    ['Comptes', 'Vos comptes connectés, et ceux qui ont besoin de vous.', 'users'],
    ['Commentaires', 'Les commentaires de toutes vos vidéos, au même endroit.', 'comment'],
  ]
  return (
    <>
      <p>{t('Voici les trois écrans que vous utiliserez le plus :')}</p>
      <div className="dc-tour" style={{ marginTop: 8 }}>
        {screens.map(([name, what, icon]) => (
          <div key={name}><Icon name={icon} size={18} /><span className="col" style={{ gap: 2 }}><b>{t(name)}</b><span className="small">{t(what)}</span></span></div>
        ))}
      </div>
    </>
  )
}

/** Compte à rebours de la publication de test, puis son envoi. */
function TestClock({ st, now, skew }: { st: DiscussionState; now: number; skew: number }) {
  const test = st.test
  if (!test) return <p>{t('Programmation…')}</p>
  const left = remaining(test.scheduled_at, now, skew)
  if (test.status === 'SCHEDULED' && !left.expired) {
    return (
      <>
        <p>{t('C’est programmé. Publication dans')}</p>
        <p className="dc-clock" aria-live="off"><Icon name="clock" size={18} /> {left.label}</p>
      </>
    )
  }
  if (test.status === 'AWAITING_ROUTINE' || test.status === 'ROUTINE_CLAIMED') return <p>{t('C’est l’heure : votre routine Instagram la publie.')}</p>
  if (!['PUBLISHED', 'FAILED', 'INBOX', 'CANCELLED'].includes(test.status)) return <p>{t('C’est l’heure : envoi en cours…')}</p>
  return <p>{t('C’est l’heure : la vidéo est partie.')}</p>
}

// ------------------------------------------------------- réponse attendue ---

interface ActionProps {
  st: DiscussionState | null; a: Answers; step: Step; skew: number; busy: boolean
  answer: (p: Partial<Answers>) => Promise<void>; reload: () => Promise<void>
  setSt: (f: (s: DiscussionState | null) => DiscussionState | null) => void; setErr: (e: string) => void
  comments: TestComments | null; setComments: (c: TestComments) => void
}

/** Puces d'un dictionnaire de libellés (clé -> texte français). */
function opts<K extends string>(o: Record<K, string>): [K, string][] {
  return (Object.keys(o) as K[]).map(k => [k, t(o[k])])
}

function Chips<T extends string | number>({ options, onPick, disabled }: { options: [T, string, ReactNode?][]; onPick: (v: T) => void; disabled?: boolean }) {
  return (
    <div className="dc-chips" role="group" aria-label={t('Réponses proposées')}>
      {options.map(([v, label, icon]) => (
        <button key={String(v)} type="button" className="dc-chip" disabled={disabled} onClick={() => onPick(v)}>{icon}{label}</button>
      ))}
    </div>
  )
}

function Action(p: ActionProps) {
  const { st, a, step, busy, answer } = p
  switch (step) {
    case 'who': return <Chips options={opts(WHO)} disabled={busy} onPick={who => answer({ who })} />
    case 'count': return <Chips options={opts(COUNT)} onPick={count => answer({ count })} />
    case 'platforms': return <PlatformsPick initial={a.platforms || []} onDone={platforms => answer({ platforms })} />
    case 'drive': return <Chips options={opts(DRIVE)} onPick={drive => answer({ drive })} />
    case 'per_time': return <Chips options={PER_TIME.map(n => [n, t('Environ {n}', { n })] as [number, string])} onPick={per_time => answer({ per_time })} />
    case 'video': return <VideoPick {...p} />
    case 'typical': return <Chips options={opts(TYPICAL)} onPick={typical => answer({ typical })} />
    case 'caption': return <Chips options={opts(CAPTION)} onPick={caption => answer({ caption })} />
    case 'caption_edit': return <CaptionEditor {...p} />
    case 'connect': return <Connect {...p} />
    case 'schedule': return <Schedule {...p} />
    case 'palette': return (
      <Chips options={PALETTES.map(x => [x.id, t(x.label), <span key="s" className="dc-swatch" style={{ background: x.color }} aria-hidden="true" />] as [typeof x.id, string, ReactNode])}
             onPick={palette => { setAppearance({ palette }); answer({ palette }) }} />
    )
    case 'theme': return <Chips options={THEMES.map(x => [x.id, t(x.label)] as [typeof x.id, string])} onPick={theme => { setAppearance({ theme }); answer({ theme }) }} />
    case 'notif': return <NotifPick {...p} />
    case 'tour': return <Chips options={[['ok', t('Compris')]]} onPick={() => answer({ tour_done: true })} />
    case 'waiting': return <p className="small muted" style={{ margin: 0 }}>{t('La vidéo part dans un instant.')}</p>
    case 'comment': return <CommentWatch {...p} />
    case 'finalise': return st ? <FinaliseStep {...p} st={st} /> : null
  }
}

function PlatformsPick({ initial, onDone }: { initial: Platform[]; onDone: (p: Platform[]) => void }) {
  const [sel, setSel] = useState<Platform[]>(initial)
  return (
    <>
      <div className="dc-chips" role="group" aria-label={t('Plateformes')}>
        {PLATFORMS.map(p => (
          <button key={p} type="button" className="dc-chip" aria-pressed={sel.includes(p)}
                  onClick={() => setSel(cur => cur.includes(p) ? cur.filter(x => x !== p) : [...cur, p])}>
            <PlatformLogo platform={p} size={18} />{PLATFORM_LABEL[p]}
          </button>
        ))}
      </div>
      <div><button type="button" className="btn btn-primary" disabled={!sel.length} onClick={() => onDone(sel)}>{t('Valider')}</button></div>
    </>
  )
}

function VideoPick({ st, answer, reload, setErr }: ActionProps) {
  const max = st?.platform_limits.upload_max_bytes ?? 1024 ** 3
  const [progress, setProgress] = useState<number | null>(null)
  const [name, setName] = useState('')
  const pick = async (f: File | null) => {
    if (!f) return
    setErr('')
    if (f.size > max) { setErr(t('Vidéo trop volumineuse ({max} au plus).', { max: sizeText(max) })); return }
    setName(f.name); setProgress(0)
    try {
      const seconds = await videoSeconds(f)
      const title = f.name.replace(/\.[^.]+$/, '').replaceAll(/[_-]+/g, ' ').trim().slice(0, 100) || t('Ma vidéo')
      const plan = await createJourneyVideo({ file_name: f.name, video_size: f.size, title, caption: '' })
      for (let i = 0; i < plan.part_count; i++) {
        await putPart(plan.post_id, i, f.slice(i * plan.part_size, Math.min(f.size, (i + 1) * plan.part_size)))
        setProgress((i + 1) / plan.part_count)
      }
      await answer(seconds ? { video_seconds: Math.round(seconds) } : {})
      await reload()
    } catch (e) { setErr((e as Error).message) } finally { setProgress(null) }
  }
  const busy = progress != null
  return (
    <div className="dc-card">
      {st?.video && !busy && <Msg>{t('Choisissez de nouveau la vidéo : l’envoi précédent n’est pas allé au bout.')}</Msg>}
      {busy ? (
        <div className="col" style={{ gap: 6 }} role="status">
          <span className="small">{t('Envoi de {name}… {p} %', { name, p: Math.round((progress || 0) * 100) })}</span>
          <span className="pc-bar"><span style={{ width: `${Math.round((progress || 0) * 100)}%` }} /></span>
        </div>
      ) : (
        <label className="btn btn-primary btn-block">
          <Icon name="upload" />{t('Choisir une vidéo')}
          <input type="file" accept="video/*,.mp4,.mov,.webm" className="sr-only" onChange={e => pick(e.target.files?.[0] || null)} />
        </label>
      )}
      <span className="tiny muted">{t('Elle est gardée sur les serveurs de Chapote le temps de votre inscription, puis rangée dans votre Google Drive. {max} au plus.', { max: sizeText(max) })}</span>
    </div>
  )
}

/** Durée d'un fichier vidéo lue par le navigateur (null si illisible). */
function videoSeconds(f: File): Promise<number | null> {
  return new Promise(resolve => {
    const url = URL.createObjectURL(f)
    const el = document.createElement('video')
    let over = false
    const done = (v: number | null) => { if (over) return; over = true; el.removeAttribute('src'); el.load(); URL.revokeObjectURL(url); resolve(v) }
    el.preload = 'metadata'
    el.addEventListener('loadedmetadata', () => done(Number.isFinite(el.duration) ? el.duration : null))
    el.addEventListener('error', () => done(null))
    window.setTimeout(() => done(null), 8000)
    el.src = url
  })
}

function CaptionEditor({ st, a, answer, reload, setErr }: ActionProps) {
  const v = st?.video
  const own = a.caption === 'own'
  const [title, setTitle] = useState(v?.title || '')
  const [caption, setCaption] = useState('')
  const [tags, setTags] = useState('')
  const [about, setAbout] = useState('')
  const [shown, setShown] = useState(own)            // champs affichés (aide : après la proposition)
  const [busy, setBusy] = useState<'' | 'suggest' | 'spelling' | 'reword' | 'save'>('')
  const [note, setNote] = useState('')
  const [before, setBefore] = useState<{ title: string; caption: string; tags: string } | null>(null)
  const ai = st?.ai.available
  const help = async (mode: 'suggest' | 'spelling' | 'reword', e?: FormEvent) => {
    e?.preventDefault(); setErr(''); setNote(''); setBusy(mode)
    try {
      const r = await captionHelp(mode === 'suggest' ? { mode, description: about } : { mode, title, caption, hashtags: parseTags(tags) })
      if (mode !== 'suggest') setBefore({ title, caption, tags })
      setTitle(r.title || title); setCaption(r.caption); setTags(r.hashtags.join(' ')); setShown(true)
      setNote(mode === 'spelling' ? (r.unchanged ? t('Rien à corriger : votre texte est gardé tel quel.') : t('J’ai seulement corrigé l’orthographe. Vos mots sont les mêmes.'))
        : mode === 'reword' ? t('Voici une autre formulation. Vous pouvez revenir à votre texte.') : t('Voici ma proposition. Modifiez ce que vous voulez.'))
    } catch (err) { setErr((err as Error).message); setShown(true) } finally { setBusy('') }
  }
  const save = async () => {
    setBusy('save'); setErr('')
    try {
      await updateJourneyVideo({ title: title.trim() || v?.title || t('Ma vidéo'), caption: withTags(caption, parseTags(tags)) })
      await reload()
      await answer({ caption_done: true })
    } catch (err) { setErr((err as Error).message) } finally { setBusy('') }
  }
  return (
    <div className="dc-card">
      {!own && !shown && (
        <form className="col" style={{ gap: 10 }} onSubmit={e => help('suggest', e)}>
          <label className="field" htmlFor="dc-about">{t('De quoi parle la vidéo ?')}
            <textarea id="dc-about" className="textarea" rows={3} maxLength={1000} value={about} onChange={e => setAbout(e.target.value)}
                      placeholder={t('Ex. : je montre comment faire un chignon qui tient toute la journée, en trois gestes')} />
          </label>
          {ai ? (
            <button className="btn btn-primary" disabled={!!busy || about.trim().length < 3}>
              {busy === 'suggest' ? <><span className="spin" aria-hidden="true" />{t('Je réfléchis…')}</> : t('Proposer un texte')}
            </button>
          ) : <Msg>{t('L’aide à l’écriture n’est pas disponible pour le moment : écrivez votre texte, je le garde tel quel.')}</Msg>}
          {ai && st?.ai.provider && <span className="tiny muted">{t('Votre description est envoyée à notre prestataire d’IA ({provider}) seulement pour proposer ce texte.', { provider: st.ai.provider })}</span>}
          <button type="button" className="linkbtn small" onClick={() => setShown(true)}>{t('Finalement, je l’écris moi-même')}</button>
        </form>
      )}
      {shown && (
        <>
          {note && <p className="small" role="status" style={{ margin: 0 }}>{note}</p>}
          <label className="field" htmlFor="dc-title">{t('Titre')}
            <input id="dc-title" className="input" value={title} maxLength={100} onChange={e => setTitle(e.target.value)} />
          </label>
          <label className="field" htmlFor="dc-caption">{t('Légende')}
            <textarea id="dc-caption" className="textarea" rows={4} value={caption} maxLength={2000} onChange={e => setCaption(e.target.value)}
                      placeholder={t('Le texte sous la vidéo')} />
          </label>
          <label className="field" htmlFor="dc-tags">{t('Hashtags')}
            <input id="dc-tags" className="input" value={tags} onChange={e => setTags(e.target.value)} placeholder={t('#coiffure #tuto')}
                   autoCapitalize="none" spellCheck={false} />
          </label>
          {own && ai && (
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn btn-sm" disabled={!!busy || (!title.trim() && !caption.trim())} onClick={() => help('spelling')}>
                {busy === 'spelling' ? <span className="spin" aria-hidden="true" /> : <Icon name="check" size={16} />}{t('Corriger l’orthographe seulement')}
              </button>
              <button type="button" className="btn btn-sm btn-ghost" disabled={!!busy || (!title.trim() && !caption.trim())} onClick={() => help('reword')}>
                {busy === 'reword' ? <span className="spin" aria-hidden="true" /> : <Icon name="edit" size={16} />}{t('Reformuler')}
              </button>
            </div>
          )}
          {before && (
            <button type="button" className="linkbtn small" style={{ alignSelf: 'flex-start' }}
                    onClick={() => { setTitle(before.title); setCaption(before.caption); setTags(before.tags); setBefore(null); setNote(t('Votre texte d’origine est revenu.')) }}>
              {t('Revenir à mon texte')}
            </button>
          )}
          {!own && ai && (
            <button type="button" className="btn btn-sm btn-ghost" style={{ alignSelf: 'flex-start' }} disabled={!!busy || about.trim().length < 3} onClick={() => help('suggest')}>
              <Icon name="refresh" size={16} />{t('Proposer autre chose')}
            </button>
          )}
          <button type="button" className="btn btn-primary btn-block" disabled={!!busy || !title.trim()} onClick={save}>
            {busy === 'save' ? <span className="spin" aria-hidden="true" /> : null}{t('C’est bon, on continue')}
          </button>
        </>
      )}
    </div>
  )
}

function Connect({ st, a, answer, setErr }: ActionProps) {
  // Une émission de podcast naît d'un formulaire de Mes réseaux, pas d'une connexion pendant le parcours.
  const enabled = PLATFORMS.filter(p => st?.platforms[p] && isOAuth(p))
  const order = [...(a.platforms || []).filter(p => enabled.includes(p)), ...enabled.filter(p => !(a.platforms || []).includes(p))]
  const [busy, setBusy] = useState(false)
  const go = async (p: Platform) => {
    setErr(''); setBusy(true)
    try {
      await answer({ test_platform: p })
      const { authorize_url } = await startOAuth(p, null)
      window.location.assign(authorize_url)
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  if (!order.length) return <Msg kind="err">{t('Aucune plateforme n’est disponible pour le moment. Réessayez un peu plus tard.')}</Msg>
  return <Chips options={order.map(p => [p, t('Connecter {platform}', { platform: PLATFORM_LABEL[p] }), <PlatformLogo key="l" platform={p} size={18} />] as [Platform, string, ReactNode])} disabled={busy} onPick={go} />
}

function Schedule(props: ActionProps) {
  const { st, a, reload, setErr } = props
  const accounts = st?.accounts.filter(x => x.can_publish) ?? []
  const preferred = accounts.find(x => x.platform === a.test_platform) || accounts[0]
  const [key, setKey] = useState(preferred ? keyOf(preferred) : '')
  const acc = accounts.find(x => keyOf(x) === key)
  const [opts, setOpts] = useState<Record<string, Opts>>({})
  const [ci, setCi] = useState<Record<string, CreatorInfo | 'loading' | { error: string }>>({})
  const [busy, setBusy] = useState(false)
  const o = acc ? opts[keyOf(acc)] ?? defaults(acc) : null
  const set = <T extends Opts>(p: Partial<T>) => acc && setOpts(cur => ({ ...cur, [keyOf(acc)]: { ...(cur[keyOf(acc)] ?? defaults(acc)), ...p } as Opts }))
  const keyChanged = useChangedOrMount(key)
  if (keyChanged && acc && COMPOSER[acc.platform].needsCreatorInfo && !ci[keyOf(acc)]) setCi(c => ({ ...c, [keyOf(acc)]: 'loading' }))
  const asked = useRef(new Set<string>())
  useEffect(() => {
    if (!acc || ci[keyOf(acc)] !== 'loading' || asked.current.has(keyOf(acc))) return
    asked.current.add(keyOf(acc))
    creatorInfo(acc.id).then(x => setCi(c => ({ ...c, [keyOf(acc)]: x }))).catch(e => setCi(c => ({ ...c, [keyOf(acc)]: { error: (e as Error).message } })))
  }, [key]) // eslint-disable-line react-hooks/exhaustive-deps -- relu quand le compte choisi change ; acc en dérive et ci est lu à ce moment (un compte déjà lu ne se relit pas)
  const problem = (() => {
    if (!acc || !o) return t('connectez un compte qui peut publier')
    // Problème du compte dans le parcours (TikTok : options du créateur, visibilité ; YouTube : public enfant).
    const p = COMPOSER[acc.platform].journey?.problem(o, ci[keyOf(acc)])
    if (p === 'reading') return t('lecture des options du compte en cours')
    if (p === 'cannot_post') return t('ce compte TikTok ne peut pas publier pour le moment')
    if (p === 'privacy') return t('choisissez qui peut voir la vidéo')
    if (p === 'kids') return t('indiquez si la vidéo est conçue pour les enfants')
    return ''
  })()
  const go = async () => {
    if (!acc || !o || problem) return
    setBusy(true); setErr('')
    try {
      await scheduleJourney({ targets: [{ platform: acc.platform, account_id: acc.id, options: apiOptions(acc, o) }] })
      await reload()
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const v = st?.video
  if (!st || !v) return null
  const common = { title: v.title, caption: v.caption || '' }
  // Panneau du parcours (TikTok, YouTube) et conditions à accepter (TikTok) : registre du Composer.
  const Panel = acc ? COMPOSER[acc.platform].journey?.Panel : undefined
  const Legal = acc ? COMPOSER[acc.platform].legal?.Note : undefined
  if (!accounts.length) return <><Msg kind="err">{t('Ce compte ne peut pas publier pour le moment. Connectez-en un autre.')}</Msg><Connect {...props} /></>
  return (
    <div className="col" style={{ gap: 10 }}>
      {accounts.length > 1 && (
        <div className="dc-chips" role="radiogroup" aria-label={t('Compte de l’essai')}>
          {accounts.map(x => (
            <button key={keyOf(x)} type="button" role="radio" aria-checked={keyOf(x) === key} aria-pressed={keyOf(x) === key} className="dc-chip" onClick={() => setKey(keyOf(x))}>
              <PlatformLogo platform={x.platform} size={16} />{x.name || PLATFORM_LABEL[x.platform]}
            </button>
          ))}
        </div>
      )}
      {acc && o && Panel && (
        <div className="dc-card"><Panel account={acc} o={o} ci={ci[keyOf(acc)]} busy={busy} set={p => set(p)} media={{ src: null, duration: v.duration_sec }} common={common} /></div>
      )}
      <div className="dc-chips">
        <button type="button" className="dc-chip" aria-pressed="true" disabled={busy || !!problem} onClick={go}>
          {busy ? <span className="spin" aria-hidden="true" /> : <Icon name="clock" size={16} />}{t('D’accord, dans {n} minutes', { n: st.test_lead_minutes })}
        </button>
      </div>
      {problem && <p className="tiny muted" style={{ margin: 0 }}>{t('Il manque : {items}.', { items: problem })}</p>}
      {Legal && <p className="tiny muted" style={{ margin: 0 }}><Legal branded={false} /></p>}
    </div>
  )
}

function NotifPick({ answer, setErr }: ActionProps) {
  const [busy, setBusy] = useState(false)
  const pick = async (choice: keyof typeof NOTIF) => {
    setBusy(true); setErr('')
    try {
      if (choice !== 'skip') {
        const s = await getNotifSettings()
        const prefs = notifPrefs(s.types as NotifTypeLite[], choice)
        if (Object.keys(prefs).length) await patchNotifSettings({ prefs })
      }
      await answer({ notif: choice })
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  return <Chips options={opts(NOTIF)} disabled={busy} onPick={pick} />
}

/** Commentaire guetté sous la publication de test : relu toutes les 20 s, pendant 10 minutes au plus. */
function CommentWatch({ st, answer, comments, setComments }: ActionProps) {
  const watchMs = (st?.comment_watch_minutes ?? 10) * 60_000
  const [mountedAt] = useState(() => Date.now())
  const since = st?.test?.published_at ? Date.parse(st.test.published_at) : mountedAt
  const done = useRef(false)
  useEffect(() => {
    let stop = false
    const poll = async () => {
      if (stop || done.current) return
      try {
        const r = await getTestComments()
        if (stop) return
        setComments(r)
        if (r.state === 'unsupported') { done.current = true; await answer({ comment: 'unsupported' }); return }
        const c = r.comments.find(x => x.mine) || r.comments[0]
        if (c) { done.current = true; await answer({ comment: 'seen', comment_text: c.text.slice(0, 300), comment_author: c.author || '', comment_mine: c.mine }); return }
      } catch { /* nouvel essai au prochain passage */ }
      if (Date.now() - since > watchMs) { done.current = true; await answer({ comment: 'none' }) }
    }
    poll()
    const h = window.setInterval(poll, COMMENT_POLL_MS)
    return () => { stop = true; window.clearInterval(h) }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- une seule veille par étape, posée au montage ; answer, setComments, since et watchMs sont lus à ce moment
  if (!comments) return <Loading label={t('Je regarde si la plateforme donne les commentaires…')} />
  return (
    <div className="col" style={{ gap: 10 }}>
      <span className="small muted row-nw" style={{ gap: 8 }} role="status"><span className="spin" aria-hidden="true" />{t('J’attends votre commentaire…')}</span>
      <Chips options={[['skip', t('Passer')]]} onPick={() => { done.current = true; answer({ comment: 'skipped' }) }} />
    </div>
  )
}

function FinaliseStep({ st, skew, setSt, reload }: ActionProps & { st: DiscussionState }) {
  const now = useNow()
  const left = remaining(st.expires_at, now, skew)
  const minutes = minutesLeft(left.ms, st.window_minutes)
  // Fin du temps : relu (410 journey_expired) -> l'écran « Le temps est écoulé ».
  useEffect(() => { if (left.known && left.expired) reload() }, [left.known, left.expired]) // eslint-disable-line react-hooks/exhaustive-deps -- seul le passage à « temps écoulé » relance ; reload est lue à ce moment
  const onState = (s: JourneyState) => setSt(cur => (cur ? { ...cur, ...s } : cur))
  return (
    <div className="col" style={{ gap: 12 }}>
      {st.window_started_at && (
        <div className={`pc-banner${urgency(left.ms) === 'urgent' ? ' urgent' : ''}`}>
          <span className="pc-clock" role="timer" aria-label={t('Temps restant : {t}', { t: left.label })}><Icon name="clock" size={18} />{left.label}</span>
          <span>{minutes > 1
            ? t('Il vous reste {n} minutes pour finaliser votre inscription et connecter un Google Drive.', { n: minutes })
            : t('Il vous reste moins d’une minute pour finaliser votre inscription et connecter un Google Drive.')}</span>
        </div>
      )}
      <Finalise st={st} onState={onState} reload={reload} />
    </div>
  )
}

function Expired({ onRestart }: { onRestart: () => void }) {
  return (
    <JourneyFrame aside={ASIDE()}>
      <div className="pc-banner expired" role="status"><Icon name="clock" size={18} />{t('Le temps est écoulé')}</div>
      <h1>{t('Votre inscription n’a pas été finalisée à temps')}</h1>
      <p className="muted">{t('La vidéo gardée par Chapote et les comptes connectés ont été effacés. Si la vidéo de test a été publiée, elle reste sur votre compte : vous pouvez la supprimer depuis la plateforme.')}</p>
      <button type="button" className="btn btn-primary btn-lg btn-block" onClick={onRestart}>{t('Recommencer')}</button>
    </JourneyFrame>
  )
}

