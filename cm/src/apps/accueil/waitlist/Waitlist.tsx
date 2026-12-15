// Liste d'attente de la bêta privée (CM_APP_AVAILABLE=false, services/cm_launch.py) : ce que voit une personne
// connectée qui n'a pas encore l'accès. La place est réservée dès l'arrivée (numéro côté API, donné une fois l'adresse
// e-mail confirmée), mais le ticket ne s'affiche qu'une fois le questionnaire finalisé : intro animée en mode story
// (« Salut Camille. Tu as une minute ? », passe seule à la suite), puis une question par écran (logique : waitlist-wizard.ts), passage automatique sur les choix uniques, brouillon
// enregistré à chaque étape (reprise au même endroit, progression visible dans /admin/beta), et enfin le ticket doré
// avec le récap modifiable. Sans finalisation, l'API relance par e-mail une semaine après l'inscription.
// « Une minute chrono* » : compte à rebours pendant les questions (waitlist-chrono.ts), mis en pause quand l'onglet est
// caché et repris là où l'API l'avait gardé ; à la fin, des petites phrases selon la façon de répondre.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, type BetaAccounts, type BetaEntry, type BetaNetwork, type BetaPrice, type BetaRole } from '../../../lib/api'
import { leaveWaitlist, saveBetaForm, sendTiming, type BetaSave } from '../api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { Brand, Msg } from '../../../ui/ui'
import { confirmDialog } from '../../../ui/confirm'
import { usePopover } from '../../../ui/popover'
import { Demo } from '../landing'
import { useSession } from '../../../lib/session'
import { useChanged } from '../../../lib/hooks'
import { getLang, t } from '../../../lib/i18n'
import { needsEmailConfirmation, otherChapoteApps, waitlistFirstName, waitlistPosition } from '../../../lib/waitlist-logic'
import WaitlistEmailCard from './WaitlistEmailCard'
import { countTone, FLOW, greetName, networkTarget, progress, resumeScreen, STEP_DONE, validHandle, type Screen } from './waitlist-wizard'
import { Chrono, clock, countdown, remarks } from './waitlist-chrono'
import { play, primeAudio, setSoundOn, soundOn } from './waitlist-sfx'
import { track } from '../../../lib/analytics'
import '../../../ui/launch.css'

type View = Screen | 'ticket' | 'name'
type Row = { id: number; p: BetaNetwork; h: string }
interface Draft {
  role: BetaRole | null; accounts: BetaAccounts | null; price: BetaPrice | null; nets: Row[]
  android: boolean; ios: boolean; notify: boolean; message: string
}

const ROLES: [BetaRole, string][] = [
  ['cm', 'Community manager'], ['createur', 'Créateur ou créatrice'], ['agence', 'Agence'], ['marque', 'Marque'], ['autre', 'Autre'],
]
const ACCOUNTS: [BetaAccounts, string][] = [['1', '1'], ['2-5', '2 à 5'], ['6-20', '6 à 20'], ['20+', 'Plus de 20']]
const PRICES: [BetaPrice, string][] = [
  ['gratuit', 'Seulement si c’est gratuit'], ['0-5', 'Moins de 5 €'], ['5-10', '5 à 10 €'], ['10-20', '10 à 20 €'],
  ['20-50', '20 à 50 €'], ['50+', 'Plus de 50 €'], ['nsp', 'Je ne sais pas encore'],
]
// Champs fixes du formulaire de la bêta (contrat de l'API waitlist, BetaNetwork) : une nouvelle plateforme n'y ajoute
// pas de champ, d'où une liste à part du registre (comme mobile/src/apps/accueil/waitlist/WaitlistScreen.tsx). Idem pour `rawNet` plus bas :
// YouTube y est saisi en @chaîne ou lien, Facebook en nom ou lien de Page, les autres en @pseudo (validHandle,
// waitlist-wizard.ts).
const NETS: [BetaNetwork, string, string][] = [
  ['instagram', 'Instagram', '@pseudo Instagram'], ['tiktok', 'TikTok', '@pseudo TikTok'], ['youtube', 'YouTube', '@chaîne YouTube'],
  ['threads', 'Threads', '@pseudo Threads'], ['facebook', 'Facebook', 'Page Facebook (nom ou lien)'],
]
const rawNet = (p: BetaNetwork) => p === 'youtube' || p === 'facebook'
const netErr = (p: BetaNetwork) => p === 'youtube' ? '@chaîne ou lien de la chaîne YouTube.'
  : p === 'facebook' ? 'Nom de la Page (lettres, chiffres, point) ou lien facebook.com.'
  : 'Pseudo sans espace ni accent (lettres, chiffres, point, tiret bas).'
const MAX_NETS = 30
let rowSeq = 0
const row = (p: BetaNetwork, h = ''): Row => ({ id: ++rowSeq, p, h })
const defaultRows = () => NETS.map(([p]) => row(p))
/** Chrono repris de l'API ; une demande commencée puis quittée compte une pause au retour. */
function newChrono(e: BetaEntry | null): Chrono {
  const c = new Chrono(e?.timing)
  if (e && !e.filled_at && (e.timing?.active_ms || 0) > 0) c.t.resumes += 1
  return c
}
const EMPTY: Draft = { role: null, accounts: null, price: null, nets: [], android: false, ios: false, notify: true, message: '' }

function fromEntry(e: BetaEntry | null): Draft {
  if (!e) return { ...EMPTY, nets: defaultRows() }
  const nets = (e.networks || []).map(n => row(n.p, n.h))
  return {
    role: e.role, accounts: e.accounts, price: e.price, nets: nets.length ? nets : defaultRows(),
    android: !!e.android, ios: !!e.ios, notify: e.notify, message: e.message || '',
  }
}

const label = <K extends string>(list: [K, string, ...string[]][], v: K | null) => v ? t(list.find(r => r[0] === v)?.[1] || '') : ''
const filledNets = (d: Draft) => d.nets.filter(n => n.h.trim())

const dateFmt = (iso: string | null | undefined) => {
  if (!iso) return ''
  try { return new Intl.DateTimeFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR', { day: 'numeric', month: 'long' }).format(new Date(iso)) } catch { return '' }
}
const numFmt = (n: number) => { try { return new Intl.NumberFormat(getLang() === 'en' ? 'en-GB' : 'fr-FR').format(n) } catch { return String(n) } }
const reducedMotion = () => { try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches } catch { return false } }

/* — Pictos (trait de 1,8, comme le reste de l'app) — */
function Ico({ children, size = 24 }: { children: ReactNode; size?: number }) {
  return <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
}
const ROLE_ICON: Record<BetaRole, ReactNode> = {
  cm: <Ico><path d="M4 5.5h16v10H9l-5 4v-14z" /><path d="M8 9.5h8M8 12.5h5" /></Ico>,
  createur: <Ico><rect x="3" y="6.5" width="12.5" height="11" rx="2.5" /><path d="M15.5 10.5l5-3v9l-5-3" /></Ico>,
  agence: <Ico><path d="M4 20.5V5.5l8-2v17" /><path d="M12 9.5l8 2v9" /><path d="M7 8h2M7 11.5h2M7 15h2M15 14h2M15 17h2M2.5 20.5h19" /></Ico>,
  marque: <Ico><path d="M3.5 12.2V4.5a1 1 0 011-1h7.7l8.3 8.3a1.4 1.4 0 010 2l-6.2 6.2a1.4 1.4 0 01-2 0L3.5 12.2z" /><circle cx="8" cy="8" r="1.4" /></Ico>,
  autre: <Ico><circle cx="12" cy="12" r="8.5" /><path d="M8 12h.01M12 12h.01M16 12h.01" strokeWidth="2.6" /></Ico>,
}
function UserIcon() { return <Ico size={20}><circle cx="12" cy="8.5" r="3.8" /><path d="M4.5 20c1.2-3.6 4.1-5.3 7.5-5.3s6.3 1.7 7.5 5.3" /></Ico> }
function LogoutIcon() { return <Ico size={20}><path d="M14.5 4.5h3a2 2 0 012 2v11a2 2 0 01-2 2h-3" /><path d="M10 8l-4 4 4 4M6 12h10" /></Ico> }
function SoundIcon({ on }: { on: boolean }) {
  return <Ico size={20}><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z" />{on
    ? <><path d="M15.5 9a4 4 0 010 6" /><path d="M18 6.5a7.5 7.5 0 010 11" /></>
    : <path d="M16 9.5l5 5M21 9.5l-5 5" />}</Ico>
}
function StopwatchIcon() { return <Ico size={16}><circle cx="12" cy="13.5" r="7" /><path d="M12 13.5V10M10 2.8h4M18.4 6.6l1.3-1.3" /></Ico> }
function Tick() {
  return <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>
}
function Pencil() {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z" /><path d="M13.5 6.5l4 4" /></svg>
}
function Arrow({ back }: { back?: boolean }) {
  return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" style={back ? { transform: 'scaleX(-1)' } : undefined}><path d="M5 12h14M13 6l6 6-6 6" /></svg>
}
function AndroidMark({ size = 22 }: { size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path fill="#34A853" d="M6 18c0 .55.45 1 1 1h1v3.5a1.5 1.5 0 003 0V19h2v3.5a1.5 1.5 0 003 0V19h1c.55 0 1-.45 1-1V8H6v10zM3.5 8A1.5 1.5 0 002 9.5v7a1.5 1.5 0 003 0v-7A1.5 1.5 0 003.5 8zm17 0a1.5 1.5 0 00-1.5 1.5v7a1.5 1.5 0 003 0v-7A1.5 1.5 0 0020.5 8zm-4.97-5.84l1.3-1.3a.5.5 0 10-.7-.7l-1.48 1.47A5.96 5.96 0 0012 1c-.96 0-1.86.23-2.66.63L7.85.15a.5.5 0 10-.7.7l1.31 1.31A5.97 5.97 0 006 7h12a5.97 5.97 0 00-2.47-4.84zM10 5H9V4h1v1zm5 0h-1V4h1v1z" />
    </svg>
  )
}
function PhoneMark({ size = 22 }: { size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" aria-hidden="true">
      <rect x="6.5" y="2.5" width="11" height="19" rx="2.6" /><path d="M10.5 5h3" /><path d="M11 18.6h2" />
    </svg>
  )
}

/* — Compteur qui défile jusqu'au numéro (intro) — */
function useCountUp(to: number, run: boolean, ms = 1300, delay = 650, fromRatio = 0.92) {
  const [n, setN] = useState(() => (run && !reducedMotion() ? Math.max(0, Math.round(to * fromRatio)) : to))
  const countChanged = useChanged(to, run, ms, delay, fromRatio)
  if (countChanged && (!run || reducedMotion())) setN(to)
  useEffect(() => {
    if (!run || reducedMotion()) return
    const from = Math.max(0, Math.round(to * fromRatio))
    let raf = 0
    const start = performance.now() + delay
    const step = (now: number) => {
      const k = Math.min(1, Math.max(0, (now - start) / ms))
      setN(Math.round(from + (to - from) * (1 - Math.pow(1 - k, 3))))
      if (k < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [to, run, ms, delay, fromRatio])
  return n
}

/* — Texte animé : lettre par lettre (intro), mot par mot (questions) — */
function Letters({ text, from = 0, step = 45 }: { text: string; from?: number; step?: number }) {
  return <>{[...text].map((c, i) => (
    <span key={i} className="wz-l" style={{ '--d': `${from + i * step}ms` } as React.CSSProperties}>{c === ' ' ? '\u00a0' : c}</span>
  ))}</>
}
function Words({ text }: { text: string }) {
  const words = text.split(' ')
  return <>{words.map((w, i) => (
    <span key={i}><span className="wz-w" style={{ '--i': i } as React.CSSProperties}>{w}</span>{i < words.length - 1 ? ' ' : ''}</span>
  ))}</>
}
/* Étincelles (fin du compteur de l'intro, barre de progression, compteur des comptes). */
function Sparks({ n = 10, className = '' }: { n?: number; className?: string }) {
  return <span className={`wz-sparks ${className}`} aria-hidden="true">{Array.from({ length: n }, (_, i) => (
    <i key={i} style={{ '--a': `${(360 / n) * i + (i % 2 ? 12 : 0)}deg`, '--r': `${26 + (i % 3) * 10}px` } as React.CSSProperties} />
  ))}</span>
}

/* — Intro, en mode story : barre qui se remplit en haut, puis la 1re question arrive seule. Toucher (ou Entrée, Espace,
   →) passe tout de suite, doigt appuyé met en pause, comme une story ; aussi en pause onglet caché ou menu ouvert.
   Texte réduit au strict minimum (03/12/2026). Plus de bouton « C'est parti » ni de champ prénom ici (beaucoup quittaient la page sur ce clic, 03/12/2026) : sans
   prénom connu (inscription par e-mail), il est demandé à la fin, pour le ticket.
   Compte Chapote venu d'une autre app (`from` : chapote.fr, music), pas encore membre de CM : rejoindre la bêta reste un
   choix, donc pas de story ici, une phrase et le bouton « Rejoindre la bêta ». — */
const STORY_MS = 3500                      // 2 lignes à lire : « Salut Kiwi. Tu as une minute ? »
const HOLD_MS = 220                       // au-delà, le doigt posé est une pause, pas un toucher
type GoAction = 'auto' | 'toucher' | 'clavier' | 'lien'
function Intro({ name, hold, onGo, from }: { name: string; hold: boolean; onGo: (action: GoAction) => void; from: string[] }) {
  const [skip, setSkip] = useState(false)
  const [held, setHeld] = useState(false)
  const [hidden, setHidden] = useState(() => document.visibilityState === 'hidden')
  const press = useRef<{ at: number; timer: number } | null>(null)
  const first = greetName(name)
  const goRef = useRef(onGo)
  useLayoutEffect(() => { goRef.current = onGo })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.isComposing || e.metaKey || e.ctrlKey || e.altKey || !['Enter', ' ', 'ArrowRight'].includes(e.key)) return
      const el = document.activeElement as HTMLElement | null
      if (el && el !== document.body && !el.closest('.wz-intro')) return     // bouton de l'en-tête (son, déconnexion)
      e.preventDefault(); goRef.current('clavier')
    }
    const vis = () => setHidden(document.visibilityState === 'hidden')
    window.addEventListener('keydown', onKey)
    document.addEventListener('visibilitychange', vis)
    return () => { window.removeEventListener('keydown', onKey); document.removeEventListener('visibilitychange', vis) }
  }, [])
  useEffect(() => () => { if (press.current) window.clearTimeout(press.current.timer) }, [])
  // Bande-son de l'intro, calée sur les animations : souffle sous les lettres, coup sourd au prénom. Rien si l'appareil
  // demande moins d'animations. (Le numéro dans la bêta n'est plus ici mais sur le ticket, une fois la demande finie.)
  const skipRef = useRef(false)
  useLayoutEffect(() => { skipRef.current = skip })
  useEffect(() => {
    if (reducedMotion()) return
    const at = (ms: number, fn: () => void) => window.setTimeout(() => { if (!skipRef.current) fn() }, ms)
    const hs = [at(80, () => play('rise')), at(first ? 470 : 300, () => play('thump'))]
    return () => hs.forEach(h => window.clearTimeout(h))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- bande-son jouée une fois au montage ; first, lu à ce moment, ne la rejoue pas si le prénom change

  const down = (e: React.PointerEvent) => {
    if (e.button > 0) return
    if (press.current) window.clearTimeout(press.current.timer)
    press.current = { at: performance.now(), timer: window.setTimeout(() => { setHeld(true); setSkip(true) }, HOLD_MS) }
  }
  const up = () => {
    const p = press.current
    if (!p) return
    press.current = null
    window.clearTimeout(p.timer)
    if (performance.now() - p.at < HOLD_MS) goRef.current('toucher')   // un toucher : la suite
    else setHeld(false)                                       // fin de la pause
  }
  const cancel = () => { if (press.current) { window.clearTimeout(press.current.timer); press.current = null } setHeld(false) }
  const paused = held || hidden || hold
  const story = from.length === 0

  return (
    <section className={`wz-intro${story ? ' wz-story' : ''}${skip ? ' wz-skip' : ''}${paused ? ' paused' : ''}`} aria-labelledby="wz-hello"
             {...(story ? { onPointerDown: down, onPointerUp: up, onPointerCancel: cancel, onPointerLeave: cancel, onContextMenu: (e: React.MouseEvent) => e.preventDefault() } : {})}>
      <div className="wz-orbs" aria-hidden="true"><i /><i /><i /><span className="wz-floor" /></div>
      {story && (
        <div className="wz-story-bar" aria-hidden="true">
          <i style={{ animationDuration: `${STORY_MS}ms` }} onAnimationEnd={e => { if (e.target === e.currentTarget) goRef.current('auto') }} />
        </div>
      )}
      <div className="wz-intro-in">
        <p className="wz-rise lw-eyebrow wz-eyebrow" style={{ '--d': '0ms' } as React.CSSProperties}><i aria-hidden="true" />{t('Bêta privée · Chapote CM')}</p>
        <h1 id="wz-hello" className="wz-hello">
          <span className="wz-hi" aria-label={first ? t('Salut') : t('Salut !')}><Letters text={first ? t('Salut') : t('Salut !')} from={100} /></span>{' '}
          {first && <span className="wz-name" style={{ '--d': '420ms' } as React.CSSProperties}>{first}.</span>}
        </h1>
        <p className="wz-rise wz-count" style={{ '--d': '520ms' } as React.CSSProperties}>{t('Tu as une minute ?')}</p>
        {story ? (
          <button type="button" className="wz-rise wz-story-skip" style={{ '--d': '900ms' } as React.CSSProperties}
                  onPointerDown={e => e.stopPropagation()} onPointerUp={e => e.stopPropagation()} onClick={() => goRef.current('lien')}>
            <span className="wz-story-touch">{t('Touche l’écran pour passer')}</span>
            <span className="wz-story-click">{t('Passer')}</span>
            <Arrow />
          </button>
        ) : (
          <>
            <p className="wz-rise wz-from" style={{ '--d': '760ms' } as React.CSSProperties}>
              {t('Ton compte Chapote ({apps}) marche aussi ici. Chapote CM est en bêta privée : rejoins-la pour y avoir accès.', { apps: from.join(', ') })}
            </p>
            <button type="button" className="wz-rise btn btn-primary btn-lg wz-join" style={{ '--d': '1000ms' } as React.CSSProperties}
                    onClick={() => goRef.current('lien')}>{t('Rejoindre la bêta')}<Arrow /></button>
          </>
        )}
      </div>
    </section>
  )
}
const ordinal = (n: number) => { const s = n % 100; return s >= 11 && s <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] || 'th' }

/* — Récap (à côté sur ordinateur, dans une fenêtre sur téléphone, sous le ticket) — */
function Recap({ d, name, onEdit, canEdit, pencils }: {
  d: Draft; name: string; onEdit: (v: View) => void; canEdit: (v: View) => boolean; pencils?: boolean
}) {
  const nets = filledNets(d)
  const items: [View, string, ReactNode][] = [
    ['name', t('Prénom'), name.trim()],
    ['role', t('Tu es'), label(ROLES, d.role)],
    ['accounts', t('Comptes gérés'), label(ACCOUNTS, d.accounts)],
    ['networks', t('Réseaux'), nets.length ? (
      <span className="lw-handles">{nets.map(n => <span key={n.id}><PlatformLogo platform={n.p} size={15} />{rawNet(n.p) ? n.h.trim() : `@${n.h.trim().replace(/^@/, '')}`}</span>)}</span>
    ) : ''],
    ['price', t('Budget par mois'), label(PRICES, d.price)],
    ['tests', t('Tests des apps'), [d.android && t('Android'), d.ios && t('iPhone')].filter(Boolean).join(' · ')],
    ['message', t('Ton message'), d.message.trim() ? <span className="wz-quote">« {d.message.trim()} »</span> : ''],
  ]
  return (
    <dl className={`wz-recap${pencils ? ' pencils' : ''}`}>
      {items.map(([v, k, val]) => {
        const can = canEdit(v)
        const body = <><dt>{k}</dt><dd>{val || <span className="wz-empty">—</span>}</dd></>
        return (
          <div key={v} className={`wz-recap-row${val ? ' set' : ''}`}>
            {can ? (
              <button type="button" className="wz-recap-btn" onClick={() => onEdit(v)} aria-label={t('Modifier : {k}', { k })}>
                {body}{pencils && <span className="wz-pencil"><Pencil /></span>}
              </button>
            ) : <div className="wz-recap-btn" aria-disabled="true">{body}</div>}
          </div>
        )
      })}
    </dl>
  )
}

/* — Confettis du ticket : explosion plein écran, puis chute — */
const CONFETTI = Array.from({ length: 72 }, (_, i) => ({
  dx: Math.round(Math.sin(i * 2.399) * 46),            // vw, réparti tout autour (angle d'or)
  up: 18 + ((i * 37) % 30),                            // vh : hauteur du jet
  r: (i * 53) % 360, d: (i % 9) * 35, dur: 1700 + ((i * 131) % 900),
  c: ['#f6c945', '#ff6a3d', '#30d158', '#0071e3', '#d63384', '#fff3c4', '#ffd36e'][i % 7], round: i % 4 === 0,
}))

export default function Waitlist() {
  const { me, identity, launch, reloadLaunch, refresh, signOut, signOutAll } = useSession()
  const [menu, setMenu] = useState(false)                     // fenêtre « Se déconnecter »
  const menuBtn = useRef<HTMLButtonElement>(null)
  const menuPanel = useRef<HTMLDivElement>(null)
  const menuPopover = usePopover(menuPanel, menu, {
    trigger: menuBtn, anchor: menuBtn, inline: true, place: { align: 'end', gap: 8 }, onClose: () => setMenu(false),
  })
  const [sound, setSound] = useState(soundOn)                 // sons du questionnaire (réglage de cet appareil)
  const entry = launch?.entry ?? null
  const position = waitlistPosition(launch)
  const unconfirmed = needsEmailConfirmation(launch)
  const filled = !!entry?.filled_at

  const googleName = waitlistFirstName(me, identity?.first_name)
  const [name, setName] = useState(googleName)
  const askName = !googleName                                 // inscription par e-mail : pas de prénom connu
  const [d, setD] = useState<Draft>(() => fromEntry(entry))
  const [view, setView] = useState<View>(() => (filled ? 'ticket' : resumeScreen(entry?.step)))
  const [dir, setDir] = useState<'fwd' | 'back'>('fwd')
  const [editing, setEditing] = useState(false)              // arrivé depuis le ticket (crayon) : on y retourne
  const [furthest, setFurthest] = useState(() => (filled ? STEP_DONE : entry?.step || 0))
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [rowErr, setRowErr] = useState<Record<number, string>>({})
  const [celebrate, setCelebrate] = useState(false)
  const [saved, setSaved] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
  const [leaving, setLeaving] = useState<'fwd' | 'back' | null>(null)   // l'écran sort avant que le suivant entre
  const timeRef = useRef<HTMLDialogElement>(null)
  const [timeOpen, setTimeOpen] = useState(false)
  const [adding, setAdding] = useState(false)
  const [focusRow, setFocusRow] = useState<{ row: number } | null>(null)
  const recapRef = useRef<HTMLDialogElement>(null)
  const queue = useRef<Promise<unknown>>(Promise.resolve())
  const lock = useRef(false)
  const init = useRef(!!entry)
  const snap = useRef<{ d: Draft; name: string } | null>(null)  // réponses avant une modification depuis le ticket
  const quiet = useRef(false)                                  // changement d'écran après un choix : le pop suffit
  // Chrono : repris de l'API ; revenir sur une demande commencée compte comme une pause.
  const chrono = useRef<Chrono>(newChrono(entry))
  const [elapsedMs, setElapsedMs] = useState(() => newChrono(entry).elapsed())

  // La session peut arriver après le premier rendu : on part de la ligne de l'API une seule fois.
  useEffect(() => {
    if (init.current || !entry) return
    init.current = true
    chrono.current = newChrono(entry)
    setElapsedMs(chrono.current.elapsed())
    setD(fromEntry(entry))
    setView(entry.filled_at ? 'ticket' : resumeScreen(entry.step))
    setFurthest(entry.filled_at ? STEP_DONE : entry.step || 0)
  }, [entry])
  const googleChanged = useChanged(googleName)
  if (googleChanged && !name && googleName) setName(googleName)

  useEffect(() => { document.title = `${t('Liste d’attente')} · Chapote CM` }, [])
  useEffect(() => {
    document.addEventListener('pointerdown', primeAudio, { once: true, capture: true })
    return () => document.removeEventListener('pointerdown', primeAudio, { capture: true })
  }, [])

  // Le chrono suit l'écran affiché : il tourne sur les questions, s'arrête au ticket et pendant une modification.
  const live = !filled && !editing && (FLOW as View[]).includes(view)
  useEffect(() => {
    if (live) chrono.current.enter(view as Screen, dir === 'back')
    else chrono.current.pause()
    setElapsedMs(chrono.current.elapsed())
  }, [view, live]) // eslint-disable-line react-hooks/exhaustive-deps -- dir, posé avec view au même changement d'écran, est lu à ce moment
  useEffect(() => {
    if (!live || view === 'intro') return
    const h = window.setInterval(() => setElapsedMs(chrono.current.elapsed()), 250)
    return () => window.clearInterval(h)
  }, [live, view])
  // Onglet caché ou page quittée : pause, et le chrono part à l'API (même si l'onglet se ferme) ; au retour, il reprend.
  useEffect(() => {
    if (!live) return
    const away = () => { chrono.current.pause(); setElapsedMs(chrono.current.elapsed()); void sendTiming(chrono.current.snapshot(), true) }
    const vis = () => { if (document.visibilityState === 'hidden') away(); else chrono.current.resume() }
    document.addEventListener('visibilitychange', vis)
    window.addEventListener('pagehide', away)
    return () => { document.removeEventListener('visibilitychange', vis); window.removeEventListener('pagehide', away) }
  }, [live])
  // L'accès peut être donné pendant que la page est ouverte : on relit l'état au retour sur l'onglet.
  useEffect(() => {
    const again = () => { if (document.visibilityState === 'visible') reloadLaunch() }
    document.addEventListener('visibilitychange', again)
    return () => document.removeEventListener('visibilitychange', again)
  }, [reloadLaunch])

  const payload = useCallback((x: Draft): BetaSave => ({
    role: x.role, accounts: x.accounts, price: x.price,
    networks: filledNets(x).map(n => ({ p: n.p, h: n.h.trim() })),
    android: x.android, ios: x.ios, notify: x.notify, message: x.message.trim() || null,
    name: name.trim() || undefined,
  }), [name])

  /** Brouillon d'une étape, à la suite des précédents (jamais deux envois qui se croisent). */
  const persist = (x: Draft, step: number) => {
    setFurthest(f => Math.max(f, step))
    const body = { ...payload(x), step, final: false, timing: chrono.current.snapshot() }
    const p = queue.current.then(() => saveBetaForm(body))
    queue.current = p.catch(() => undefined)
    return p
  }

  const finalize = async (x: Draft) => {
    setBusy(true); setErr('')
    try {
      await queue.current
      chrono.current.pause()
      if (editing) chrono.current.t.edits += 1           // le temps est figé côté API ; seules les modifications comptent
      await saveBetaForm({ ...payload(x), final: true, timing: chrono.current.snapshot() })
      await refresh()                                  // prénom du compte, numéro et date relus
      const first = !filled && !editing
      setFurthest(STEP_DONE); setEditing(false); setView('ticket'); setDir('fwd')
      if (first) { setCelebrate(true); play('chime'); track('liste_attente_ticket', { prenom_a_la_fin: view === 'name' }) } else setSaved(true)
      window.scrollTo({ top: 0, behavior: reducedMotion() ? 'auto' : 'smooth' })
    } catch (e) {
      setErr((e as ApiError).message || t('L’enregistrement n’a pas marché. Réessaie.'))
    } finally { setBusy(false) }
  }

  const goTo = (v: View, back = false) => {
    const show = () => {
      setLeaving(null); setDir(back ? 'back' : 'fwd'); setErr(''); setPicked(null); setAdding(false); setView(v)
      lock.current = false
      window.scrollTo({ top: 0 })
    }
    if (v !== 'ticket' && !quiet.current) play(back ? 'back' : 'swoosh')
    quiet.current = false
    // Sortie de l'écran (220 ms) seulement entre deux questions : l'intro et le ticket ont leur propre entrée.
    if (reducedMotion() || view === 'intro' || view === 'ticket' || v === 'ticket') { show(); return }
    lock.current = true
    setLeaving(back ? 'back' : 'fwd')
    window.setTimeout(show, 220)
  }

  /** Écran suivant (ou retour au ticket, ou finalisation). */
  const next = async (x: Draft = d) => {
    if (view === 'ticket') return
    if (editing) { await finalize(x); return }
    if (view === 'name') return
    track('liste_attente_question', { ecran: view })
    const i = FLOW.indexOf(view)
    if (view === 'message') {
      // Inscription par e-mail : le prénom, demandé ici plutôt que dans l'intro, va sur le ticket.
      if (askName && !name.trim()) { persist(x, i).catch(() => undefined); goTo('name'); return }
      await finalize(x); return
    }
    const p = persist(x, i + 1)
    if (view === 'networks') {
      // Pseudos : on attend la réponse de l'API (pseudo refusé = on reste sur l'écran).
      setBusy(true)
      try { await p } catch (e) { setErr((e as ApiError).message); setBusy(false); return }
      setBusy(false)
    }
    goTo(FLOW[i + 1])
  }
  const prev = () => {
    if (editing) {
      if (snap.current) { setD(snap.current.d); setName(snap.current.name) }   // modification abandonnée
      setEditing(false); goTo('ticket', true); return
    }
    if (view === 'name') { goTo('message', true); return }
    const i = FLOW.indexOf(view as Screen)
    if (i > 0) goTo(FLOW[i - 1], true)
  }

  /** Choix unique : sélection visible un instant, puis écran suivant tout seul. */
  const choose = <K extends 'role' | 'accounts' | 'price'>(k: K, v: Draft[K]) => {
    if (lock.current) return
    lock.current = true
    const x = { ...d, [k]: v }
    chrono.current.touch()
    play('pop')
    quiet.current = true
    setD(x); setPicked(String(v))
    window.setTimeout(() => { lock.current = false; void next(x) }, reducedMotion() ? 0 : 340)
  }

  const editFrom = (v: View) => {
    recapRef.current?.close()
    if (view === 'ticket') { snap.current = { d, name }; setEditing(true); setSaved(false); setCelebrate(false); goTo(v); return }
    if (v === 'name') return
    goTo(v, FLOW.indexOf(v as Screen) < FLOW.indexOf(view as Screen))
  }
  const canEdit = (v: View) => {
    if (view === 'ticket') return true
    if (v === 'name') return false
    const i = FLOW.indexOf(v as Screen)
    return i >= 1 && i <= Math.max(furthest, FLOW.indexOf(view as Screen)) && v !== view
  }

  // Touches 1 à 9 sur les choix uniques, sans pastille affichée (l'icône et le texte suffisent ; hors champ de saisie).
  const options = view === 'role' ? ROLES.map(r => r[0]) : view === 'accounts' ? ACCOUNTS.map(r => r[0]) : view === 'price' ? PRICES.map(r => r[0]) : null
  useEffect(() => {
    if (!options) return
    const onKey = (e: KeyboardEvent) => {
      const tag = (document.activeElement as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || e.metaKey || e.ctrlKey || e.altKey) return
      const n = Number(e.key)
      if (n >= 1 && n <= options.length) { e.preventDefault(); choose(view as 'role', options[n - 1] as never) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const clear = async () => {
    if (!await confirmDialog({ message: t('Effacer tes réponses ? Ta place reste réservée, mais tu ne recevras plus d’e-mails.'), confirmLabel: t('Effacer'), danger: true })) return
    try {
      await leaveWaitlist(); await reloadLaunch()
      chrono.current = new Chrono(null)
      setElapsedMs(0)
      setD({ ...EMPTY, notify: false, nets: defaultRows() }); setFurthest(0); setSaved(false); setCelebrate(false); setEditing(false); goTo('intro', true)
    } catch (x) { setErr((x as ApiError).message) }
  }

  const startWizard = async (action: GoAction) => {
    if (lock.current) return
    lock.current = true
    track('liste_attente_intro', { action })
    persist(d, Math.max(1, furthest)).catch(() => undefined)
    goTo(resumeScreen(Math.max(1, furthest)))
  }

  /* — Réseaux — */
  const nets = filledNets(d)
  // Ticket : le chrono final (API), ses phrases, le numéro et le temps qui défilent ; la fenêtre du chrono s'ouvre
  // toute seule après l'arrivée du ticket (première fois), puis depuis l'icône chrono de l'en-tête.
  const tmDone = view === 'ticket' && entry?.timing?.active_ms ? entry.timing : null
  const said = remarks(tmDone, { nets: nets.length, message: d.message, fasterThan: launch?.speed?.faster_than })
  const ticketN = useCountUp(position || 0, celebrate, 1000, 550, 0)
  const timeN = useCountUp(Math.round((tmDone?.active_ms || 0) / 1000), timeOpen, 1100, 250, 0)
  const openTime = () => { if (!timeRef.current?.open) { timeRef.current?.showModal(); setTimeOpen(true) } }
  useEffect(() => {
    if (!celebrate || !tmDone || !said.length) return
    const h = window.setTimeout(openTime, reducedMotion() ? 400 : 2300)
    return () => window.clearTimeout(h)
  }, [celebrate, !!tmDone]) // eslint-disable-line react-hooks/exhaustive-deps -- tmDone compte par sa présence : une relecture de la session (timing neuf) ne relance pas le délai ; said.length est lu à ce moment
  const target = networkTarget(d.accounts)
  const tone = countTone(nets.length, target)
  const setRow = (id: number, h: string) => { chrono.current.touch(); setD(x => ({ ...x, nets: x.nets.map(n => (n.id === id ? { ...n, h } : n)) })); if (rowErr[id]) setRowErr(r => Object.fromEntries(Object.entries(r).filter(([k]) => k !== String(id)))) }
  const delRow = (id: number) => setD(x => ({ ...x, nets: x.nets.filter(n => n.id !== id) }))
  const addRow = (p: BetaNetwork) => {
    const r = row(p)
    play('pop')
    setD(x => ({ ...x, nets: [...x.nets, r] })); setAdding(false); setFocusRow({ row: r.id })
  }
  // Nouvelle ligne : le curseur y va dès qu'elle est affichée.
  useEffect(() => {
    if (focusRow == null) return
    document.querySelector<HTMLElement>(`#wz-net-${focusRow.row}`)?.focus()
  }, [focusRow])
  const checkNets = () => {
    const bad: Record<number, string> = {}
    for (const n of d.nets) if (!validHandle(n.p, n.h)) bad[n.id] = t(netErr(n.p))
    setRowErr(bad)
    const first = Object.keys(bad)[0]
    if (first) { document.querySelector<HTMLElement>(`#wz-net-${first}`)?.focus(); return false }
    return true
  }

  const pct = view === 'name' ? (editing ? 100 : 95) : progress(view as Screen | 'ticket')   // prénom demandé à la fin : juste avant le ticket
  const qIndex = FLOW.indexOf(view as Screen)
  const recapCount = [name.trim(), d.role, d.accounts, nets.length, d.price, d.android || d.ios, d.message.trim()].filter(Boolean).length

  const Top = (
    <header className="lw-top">
      <Brand />
      <div className="lw-who">
        {view !== 'intro' && view !== 'ticket' && (
          <button type="button" className="wz-icon-btn wz-recap-open" onClick={() => recapRef.current?.showModal()} aria-label={t('Mes infos')} title={t('Mes infos')}>
            <UserIcon />{recapCount > 0 && <span className="wz-badge">{recapCount}</span>}
          </button>
        )}
        <button type="button" className="wz-icon-btn" onClick={() => { const on = !sound; setSoundOn(on); setSound(on); if (on) play('pop') }}
                aria-pressed={sound} aria-label={sound ? t('Couper le son') : t('Activer le son')} title={sound ? t('Couper le son') : t('Activer le son')}>
          <SoundIcon on={sound} />
        </button>
        {view === 'ticket' && tmDone && said.length > 0 && (
          <button type="button" className="wz-icon-btn wz-time-btn" onClick={openTime} aria-label={t('Ton chrono')} title={t('Ton chrono')}>
            <StopwatchIcon />
          </button>
        )}
        <div className="wz-menu">
          <button ref={menuBtn} type="button" className="wz-icon-btn" onClick={() => setMenu(m => !m)} aria-expanded={menu} aria-haspopup="dialog"
                  aria-label={t('Se déconnecter')} title={t('Se déconnecter')}><LogoutIcon /></button>
          {menu && (
            <div ref={menuPanel} popover={menuPopover} className="wz-pop" role="dialog" aria-label={t('Se déconnecter')}>
              <span className="muted small">{t('Connecté avec')}</span>
              <strong className="wz-pop-mail">{me?.email}</strong>
              <button type="button" className="btn btn-danger btn-block" onClick={signOut}><LogoutIcon />{t('Se déconnecter')}</button>
              <button type="button" className="btn btn-ghost btn-sm btn-block wz-pop-all" onClick={signOutAll}>
                <span>{t('Se déconnecter de partout')}</span><small className="muted">{t('chapote.fr, music et cm sur cet appareil')}</small>
              </button>
              <button type="button" className="btn btn-ghost btn-sm btn-block" onClick={() => setMenu(false)}>{t('Annuler')}</button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
  const Foot = (
    <footer className="lw-foot">
      <Link to="/avis">{t('Écrire à Nathan')}</Link>
      {filled && view === 'ticket' && <button type="button" className="lw-linkbtn" onClick={clear}>{t('Effacer mes réponses')}</button>}
      <Link to="/privacy">{t('Confidentialité')}</Link>
      <Link to="/terms">{t('Conditions d’utilisation')}</Link>
      <Link to="/mentions-legales">{t('Mentions légales')}</Link>
    </footer>
  )
  const emailCard = unconfirmed && <WaitlistEmailCard email={me?.email || ''} onConfirmed={reloadLaunch} />

  if (view === 'intro') {
    return (
      <div className="lw wz wz-dark">
        {Top}
        <Intro name={name} hold={menu} onGo={startWizard} from={otherChapoteApps(me)} />
      </div>
    )
  }

  /* — Écrans — */
  // Le bouton principal, en gros et fixé en bas (il arrive en glissant) ; absent sur un choix unique pas encore fait,
  // puisque le clic sur la réponse fait déjà passer à la suite.
  const ctaLabel: string | null = editing ? t('Enregistrer')
    : view === 'role' ? (d.role ? t('Suivant') : null)
    : view === 'accounts' ? (d.accounts ? t('Suivant') : null)
    : view === 'price' ? (d.price ? t('Suivant') : null)
    : view === 'networks' ? (nets.length ? t('Suivant') : t('Passer cette étape'))
    : view === 'tests' ? ((d.android || d.ios) ? t('Suivant') : t('Non merci, suivant'))
    : view === 'message' ? (askName && !name.trim() ? t('Suivant') : t('Finaliser ma demande'))
    : view === 'name' ? t('Finaliser ma demande') : null
  const ctaGo = () => {
    if (view === 'name') { void finalize(d); return }
    if (view === 'networks' && !checkNets()) return
    void next()
  }
  const left = countdown(elapsedMs)

  const tiles = <K extends string>(list: [K, string][], value: K | null, k: 'role' | 'accounts' | 'price', big = false, icons?: Record<string, ReactNode>) => (
    <div className={`wz-opts${big ? ' big' : ''}`} role="radiogroup" aria-labelledby="wz-q">
      {list.map(([v, l], i) => {
        const icon = icons?.[v]
        return (
        <button key={v} type="button" role="radio" aria-checked={value === v} className={`wz-opt${picked === v ? ' picked' : ''}`}
                onClick={() => choose(k, v as never)} style={{ '--i': i } as React.CSSProperties}>
          {icon && <span className="wz-opt-ico" aria-hidden="true">{icon}</span>}
          <span className="wz-opt-l">{t(l)}</span>
          <span className="wz-opt-ok" aria-hidden="true"><Tick /></span>
        </button>
        )
      })}
    </div>
  )

  let body: ReactNode = null
  if (view === 'name') {
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={editing ? t('Ton prénom') : t('Quel prénom sur ton ticket ?')} /></h1>
      <p className="wz-hint">{t('Affiché sur ton ticket, et dans mes e-mails.')}</p>
      <input className="input wz-big-input" value={name} onChange={e => setName(e.target.value)} maxLength={80} autoComplete="given-name"
             placeholder={t('Ex. Camille')} aria-labelledby="wz-q" autoFocus onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); void finalize(d) } }} />
    </>
  } else if (view === 'role') {
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={greetName(name) ? t('Enchanté {name} ! Tu es…', { name: greetName(name) }) : t('Pour commencer, tu es…')} /></h1>
      <p className="wz-hint">{t('Clique sur ta réponse, on passe tout seul à la suite.')}</p>
      {tiles(ROLES, d.role, 'role', false, ROLE_ICON)}
    </>
  } else if (view === 'accounts') {
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={t('Combien de comptes tu gères ?')} /></h1>
      <p className="wz-hint">{t('Tous réseaux confondus : les tiens, ceux de tes clients.')}</p>
      {tiles(ACCOUNTS, d.accounts, 'accounts', true)}
    </>
  } else if (view === 'networks') {
    body = <>
      <div className="wz-q-row">
        <h1 id="wz-q" className="wz-q"><Words text={t('Lesquels ?')} /></h1>
        <div className={`wz-counter ${tone}`} role="status" aria-live="polite">
          <b key={nets.length} className="wz-bump">{nets.length}<small>/{target}</small></b>
          {tone === 'ok' && <Sparks key={`ok-${nets.length}`} n={10} className="count" />}
          <span>{tone === 'none' ? t('Facultatif, mais ça m’aide beaucoup')
            : tone === 'low' ? t('Encore {k} pour coller à tes {range} comptes', { k: target - nets.length, range: (label(ACCOUNTS, d.accounts) || '1').toLocaleLowerCase(getLang()) })
            : t('Parfait, merci !')}</span>
        </div>
      </div>
      <p className="wz-hint">{t('Ton @pseudo ou le lien du profil. Ça me permet de voir ce que tu publies.')}</p>
      <div className="wz-nets">
        {d.nets.map(n => {
          const meta = NETS.find(x => x[0] === n.p)
          if (!meta) return null
          return (
            <div key={n.id} className={`wz-net${n.h.trim() ? ' set' : ''}`}>
              <div className="wz-net-row">
                <span className="wz-net-ico"><PlatformLogo platform={n.p} size={22} /></span>
                <input id={`wz-net-${n.id}`} className="input" value={n.h} onChange={e => setRow(n.id, e.target.value)} placeholder={t(meta[2])}
                       aria-label={t('{net} : pseudo ou lien', { net: meta[1] })} aria-invalid={!!rowErr[n.id]} maxLength={160}
                       autoCapitalize="none" autoCorrect="off" spellCheck={false}
                       onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); if (checkNets()) void next() } }} />
                <button type="button" className="wz-net-del" onClick={() => delRow(n.id)} aria-label={t('Retirer ce compte {net}', { net: meta[1] })}>
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
                </button>
              </div>
              {rowErr[n.id] && <span className="field-err" role="alert">{rowErr[n.id]}</span>}
            </div>
          )
        })}
        {d.nets.length < MAX_NETS && (adding ? (
          <div className="wz-add-pick" role="group" aria-label={t('Quel réseau ?')}>
            {NETS.map(([p, l]) => <button key={p} type="button" className="btn btn-sm" onClick={() => addRow(p)}><PlatformLogo platform={p} size={16} />{l}</button>)}
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAdding(false)}>{t('Annuler')}</button>
          </div>
        ) : (
          <button type="button" className="wz-add" onClick={() => setAdding(true)}><span aria-hidden="true">+</span>{t('Ajouter un compte')}</button>
        ))}
      </div>
    </>
  } else if (view === 'price') {
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={t('Quel budget tu mettrais par mois ?')} /></h1>
      <p className="wz-hint">{t('Juste pour m’aider, rien n’est décidé : Chapote CM est gratuit pendant la bêta.')}</p>
      {tiles(PRICES, d.price, 'price')}
    </>
  } else if (view === 'tests') {
    const toggle = (k: 'android' | 'ios', on: boolean) => { chrono.current.touch(); play('pop'); setD(x => ({ ...x, [k]: on })) }
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={t('Tester les apps avant tout le monde ?')} /></h1>
      <p className="wz-hint">{t('Coche celles qui t’intéressent : je te préviens dès qu’elles sont prêtes à tester.')}</p>
      <div className="wz-tests">
        <label className={`wz-test android${d.android ? ' on' : ''}`} htmlFor="wz-android">
          <span className="wz-test-ico"><AndroidMark size={26} /></span>
          <span className="wz-test-txt"><strong>{t('Tester l’app Android avant tout le monde')}</strong><small>{t('Sur Google Play, en avant-première.')}</small></span>
          <input id="wz-android" type="checkbox" role="switch" checked={d.android} onChange={e => toggle('android', e.target.checked)} />
          <i aria-hidden="true" />
        </label>
        <label className={`wz-test ios${d.ios ? ' on' : ''}`} htmlFor="wz-ios">
          <span className="wz-test-ico"><PhoneMark size={26} /></span>
          <span className="wz-test-txt"><strong>{t('Tester l’app iPhone avant tout le monde')}</strong><small>{t('Sur TestFlight, l’outil de test d’Apple.')}</small></span>
          <input id="wz-ios" type="checkbox" role="switch" checked={d.ios} onChange={e => toggle('ios', e.target.checked)} />
          <i aria-hidden="true" />
        </label>
      </div>
    </>
  } else if (view === 'message') {
    body = <>
      <h1 id="wz-q" className="wz-q"><Words text={t('Un dernier mot ?')} /></h1>
      <p className="wz-hint">{t('Facultatif. Comment tu publies aujourd’hui ? Qu’est-ce qui te fait perdre du temps ?')}</p>
      <textarea className="input wz-text" rows={5} maxLength={1000} value={d.message} aria-labelledby="wz-q"
                onChange={e => { chrono.current.touch(); setD(x => ({ ...x, message: e.target.value })) }} placeholder={t('Ex. Je poste à la main sur 4 comptes, chaque soir…')} />
      <label className="check" htmlFor="wz-notify">
        <input id="wz-notify" type="checkbox" checked={d.notify} onChange={e => setD(x => ({ ...x, notify: e.target.checked }))} />
        <span>{t('Préviens-moi par e-mail quand Chapote CM ouvre au public.')}</span>
      </label>
      <p className="tiny muted">{t('Tes réponses, et le temps passé sur chaque question, servent seulement à préparer la bêta. Tu peux les effacer à tout moment ; elles partent aussi avec ton compte.')} <Link to="/privacy">{t('Confidentialité')}</Link></p>
    </>
  }

  if (view === 'ticket') {
    const first = greetName(name)
    return (
      <div className="lw wz">
        {Top}
        {celebrate && <div className="wz-flash" aria-hidden="true" />}
        {celebrate && (
          <div className="wz-confetti" aria-hidden="true">
            {CONFETTI.map((c, i) => <i key={i} className={c.round ? 'round' : undefined} style={{
              '--dx': `${c.dx}vw`, '--up': `-${c.up}vh`, '--r': `${c.r}deg`, '--d': `${c.d}ms`, '--dur': `${c.dur}ms`, '--c': c.c,
            } as React.CSSProperties} />)}
          </div>
        )}
        <main className="lw-main">
          <div className="lw-col">
            <section className="lw-hero" aria-labelledby="lw-title">
              <p className="lw-eyebrow"><i aria-hidden="true" />{t('Bêta privée')}</p>
              <h1 id="lw-title"><Words text={first ? t('C’est validé, {name} !', { name: first }) : t('C’est validé !')} /></h1>
              {emailCard || (position ? (
                <p className="wz-rank">
                  {t('Tu es la')} <b>{numFmt(celebrate ? ticketN : position)}<sup>{getLang() === 'en' ? ordinal(celebrate ? ticketN : position) : position === 1 ? 're' : 'e'}</sup></b> {t('personne à rejoindre la bêta.')}
                </p>
              ) : null)}
              <p className="lw-lead">{t('J’ouvre la bêta par petits groupes, pour écouter chaque retour. Tu reçois un e-mail dès que ton accès est prêt.')}</p>

              <div className={`wz-ticket${celebrate ? ' wz-drop' : ''}`} aria-label={t('Ton ticket')}>
                <div className="wz-ticket-main">
                  <span className="wz-ticket-k">{t('Golden ticket · Bêta Chapote CM')}</span>
                  {unconfirmed
                    ? <span className="wz-ticket-s">{t('Ton numéro arrive dès que ton e-mail est confirmé')}</span>
                    : <>
                        <span className="wz-ticket-n">N°&nbsp;{position ? (celebrate ? ticketN : position) : '—'}</span>
                        <span className="wz-ticket-s">{t('Place réservée')}</span>
                      </>}
                </div>
                <div className="wz-ticket-side">
                  {name.trim() ? <span className="wz-ticket-name">{name.trim()}</span> : <span className="wz-ticket-name muted">{t('Ton prénom')}</span>}
                  {entry?.created_at && <small>{t('Inscrit le {d}', { d: dateFmt(entry.created_at) })}</small>}
                  <span className="wz-ticket-tags">
                    {d.android && <span className="wz-tag"><AndroidMark size={14} />{t('Testeur Android')}</span>}
                    {d.ios && <span className="wz-tag"><PhoneMark size={14} />{t('Testeur iPhone')}</span>}
                  </span>
                </div>
              </div>

              <ol className="lw-steps">
                <li className="done"><b aria-hidden="true"><Tick /></b><span><strong>{t('Compte créé')}</strong><small>{t('Le même que sur chapote.fr')}</small></span></li>
                <li className="done"><b aria-hidden="true"><Tick /></b><span><strong>{t('Demande finalisée')}</strong><small>{t('Merci !')}</small></span></li>
                <li className="now" aria-current="step"><b aria-hidden="true">3</b><span><strong>{t('Ton accès')}</strong><small>{t('Par e-mail, dès qu’une place s’ouvre')}</small></span></li>
              </ol>
            </section>

            {saved && <Msg kind="ok">{t('C’est enregistré.')}</Msg>}
            {err && <Msg kind="err">{err}</Msg>}

            <section className="card wz-recap-card" aria-labelledby="wz-recap-title">
              <div className="card-head">
                <h2 id="wz-recap-title">{t('Ton récap')}</h2>
                <span className="muted small">{t('Touche une ligne pour la modifier')}</span>
              </div>
              <Recap d={d} name={name} onEdit={editFrom} canEdit={canEdit} pencils />
            </section>
            {Foot}
          </div>
          <aside className="lw-aside" aria-label={t('Démo de l’app')}>
            <div className="dm-frame"><Demo /></div>
            <p>{t('En attendant, essaie la démo : c’est l’écran de l’app. Rien n’est publié.')}</p>
          </aside>
        </main>

        <dialog ref={timeRef} className="wz-sheet wz-time-sheet" aria-labelledby="wz-time-title" onClose={() => setTimeOpen(false)}
                onClick={e => { if (e.target === e.currentTarget) timeRef.current?.close() }}>
          {tmDone && (
            <div className="wz-sheet-in wz-time">
              <div className="wz-time-head">
                <span className="wz-time-ico"><StopwatchIcon /></span>
                <div>
                  <h1 id="wz-time-title" className="wz-time-title">{t('Ton chrono')}</h1>
                  <b className={`wz-time-n${tmDone.active_ms > 60_000 ? ' over' : ''}`}>
                    {clock((timeOpen ? timeN : Math.round(tmDone.active_ms / 1000)) * 1000)}{tmDone.active_ms > 60_000 && <sup>*</sup>}
                  </b>
                </div>
                {timeOpen && <Sparks n={12} className="time" />}
              </div>
              <ul>{said.map((r, i) => <li key={`${timeOpen}-${i}`} style={{ '--i': i } as React.CSSProperties}>{t(r.key, r.vars)}</li>)}</ul>
              <button type="button" className="btn btn-primary btn-lg btn-block" onClick={() => timeRef.current?.close()}>{t('Voir mon ticket')}</button>
            </div>
          )}
        </dialog>
      </div>
    )
  }

  return (
    <div className="lw wz">
      {Top}
      <main className="lw-main wz-main">
        <div className="lw-col wz-col">
          <div className="wz-top">
            {(editing || qIndex > 1 || view === 'name') ? (
              <button type="button" className="wz-back" onClick={prev} disabled={busy}>
                <span aria-hidden="true">‹</span>{editing ? t('Retour au ticket') : t('Retour')}
              </button>
            ) : <span />}
            {editing ? <span className="wz-editing"><Pencil />{t('Modification')}</span> : (
              <span className={`wz-chrono${left.over ? ' over' : ''}`} role="timer" aria-label={t('Chrono : {t}', { t: left.text })}
                    title={t('Une minute chrono, si tu es rapide')}>
                <svg viewBox="0 0 36 36" width="26" height="26" aria-hidden="true">
                  <circle cx="18" cy="18" r="15" className="wz-chrono-bg" />
                  <circle cx="18" cy="18" r="15" className="wz-chrono-fg" strokeDasharray={`${(left.left * 94.25).toFixed(2)} 94.25`} />
                </svg>
                <span className="wz-chrono-ico"><StopwatchIcon /></span>
                <b>{left.text}</b>
              </span>
            )}
          </div>
          {!editing && (
            <div className="wz-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}
                 aria-label={t('Progression de ta demande')}>
              <div className="wz-bar" style={{ '--pct': `${pct}%` } as React.CSSProperties}>
                <i />
                <span key={pct} className="wz-bar-head"><Sparks n={8} className="bar" /></span>
              </div>
            </div>
          )}
          <section key={view} className={`wz-step ${dir}${leaving ? ` leave-${leaving}` : ''}`} aria-labelledby="wz-q">
            {body}
            {err && <Msg kind="err">{err}</Msg>}
          </section>
          {emailCard}
          {Foot}
        </div>
        <aside className="wz-aside" aria-label={t('Ton récap')}>
          <h2>{t('Ton récap')}</h2>
          <Recap d={d} name={name} onEdit={editFrom} canEdit={canEdit} />
          <p className="wz-aside-note">{t('Ton ticket pour la bêta t’attend à la fin.')}</p>
        </aside>
      </main>

      {ctaLabel && (
        <div className="wz-cta" key={`${view}-${ctaLabel}`}>
          <div className="wz-cta-in">
            <button type="button" className={`btn btn-lg wz-cta-btn${view === 'networks' && !nets.length && !editing ? ' soft' : ' btn-primary'}${(view === 'message' && !(askName && !name.trim())) || view === 'name' ? (editing ? '' : ' final') : ''}`}
                    disabled={busy} onClick={ctaGo}>
              {busy ? <><span className="spin" aria-hidden="true" />{t('Enregistrement…')}</> : <>{ctaLabel}<Arrow /></>}
            </button>
          </div>
        </div>
      )}

      <dialog ref={recapRef} className="wz-sheet" aria-labelledby="wz-sheet-title" onClick={e => { if (e.target === e.currentTarget) recapRef.current?.close() }}>
        <div className="wz-sheet-in">
          <div className="card-head">
            <h1 id="wz-sheet-title" className="wz-sheet-title">{t('Ton récap')}</h1>
            <button type="button" className="btn btn-sm" onClick={() => recapRef.current?.close()}>{t('Fermer')}</button>
          </div>
          <Recap d={d} name={name} onEdit={editFrom} canEdit={canEdit} />
        </div>
      </dialog>
    </div>
  )
}
