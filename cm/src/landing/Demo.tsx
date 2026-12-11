// Démo interactive : le visiteur programme une vidéo de démonstration (comptes + heure), puis la voit passer de
// « programmée » à son statut final dans le planning. Rien n'est envoyé : tout est local.
// Sans geste du visiteur, la démo se joue toute seule quand elle est visible ; au premier geste, elle s'arrête et le
// visiteur prend la main (`keepChoice` : il garde les comptes et l'heure déjà choisis à l'écran de composition). « Animations réduites » : état final, sans lecture automatique.
// Le choix du visiteur est gardé (sessionStorage) pour le rappeler sur la page d'inscription.
import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { Platform } from '../api'
import { Glyph } from '../components/Glyph'
import { PlatformLogo } from '../components/PlatformLogo'
import { KIND_GLYPHS, kindLabel } from '../core/post-kinds.ts'
import { getLang, t } from '../i18n'
import {
  DEMO_KEY, DEMO_KIND, DEMO_KINDS, DEMO_TITLE, WHEN, choiceNames, choosable, demoNets, doneText, finalStatuses,
  hintText, parseDemoChoice, programText, statusText, type DemoChoice, type Status, type Text, type When,
} from './demo-logic.ts'
import { betaNetworkStates } from './plateformes-logic.ts'
import './demo.css'

const NETS = demoNets(betaNetworkStates())
const OPEN = choosable(NETS)
type Statuses = Partial<Record<Platform, Status>>

const tx = (x: Text) => t(x.text, x.vars)

/** Choix fait dans la démo (gardé pour l'inscription), ou null. */
export function readDemoChoice(): DemoChoice | null {
  try { return parseDemoChoice(sessionStorage.getItem(DEMO_KEY), NETS) } catch { return null }
}
export function demoChoiceText(c: DemoChoice) {
  const names = choiceNames(c, NETS)
  const list = names.length > 1 ? t('{first} et {last}', { first: names.slice(0, -1).join(', '), last: names.at(-1) }) : names[0]
  const W = WHEN[c.when]
  const time = getLang() === 'en' ? W.time : W.time.replace(':', ' h ')
  return `${list}, ${t('{when} à {time}', { when: t(W.label).toLowerCase(), time })}`
}

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

interface ComposeProps {
  on: boolean; autoOnly: boolean; user: boolean; tap: string; nets: Platform[]; when: When | null
  toggle: (p: Platform) => void; setWhen: (w: When) => void; program: () => void
}

function Compose({ on, autoOnly, user, tap, nets, when, toggle, setWhen, program }: ComposeProps) {
  const id = useId()
  const tab = autoOnly ? -1 : 0
  const ready = nets.length > 0 && when !== null
  const hint = hintText(nets.length, when)
  return (
    <div className={`dm-screen${on ? ' on' : ''}`} aria-hidden={!on}>
      <p className="dm-bar">{t('Nouvelle publication')}</p>
      <p className="dm-label" id={`${id}-k`}>{t('Type de publication')}</p>
      <ul className="dm-kinds" aria-labelledby={`${id}-k`}>
        {DEMO_KINDS.map(k => (
          <li key={k} aria-current={k === DEMO_KIND || undefined}><Glyph d={KIND_GLYPHS[k]} size={18} /><span>{t(kindLabel(k))}</span></li>
        ))}
      </ul>
      <div className="dm-video">
        <span className="dm-thumb" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M9 7.5v9l7.5-4.5z" fill="#fff" /></svg></span>
        <span><b>{t(DEMO_TITLE)}</b><small>{t('0:58 · vidéo verticale')}</small></span>
      </div>
      <p className="dm-label" id={`${id}-n`}>{t('Sur quels comptes ?')}</p>
      <div className="dm-nets" role="group" aria-labelledby={`${id}-n`}>
        {NETS.map(n => (
          <button key={n.platform} type="button" tabIndex={tab} aria-pressed={!n.off && nets.includes(n.platform)}
                  aria-disabled={n.off || undefined} className={`dm-pick${tap === n.platform ? ' tap' : ''}`}
                  onClick={() => { if (!n.off) toggle(n.platform) }}>
            <PlatformLogo platform={n.platform} size={18} /><span>{n.name}</span>
            {n.badge && <small className="dm-soon">{t(n.badge)}</small>}
          </button>
        ))}
      </div>
      <p className="dm-label">{t('Quand ?')}</p>
      <div className="dm-chips">
        {(Object.keys(WHEN) as When[]).map(k => (
          <button key={k} type="button" tabIndex={tab} aria-pressed={when === k}
                  className={`dm-chip${tap === k ? ' tap' : ''}`} onClick={() => setWhen(k)}>
            {t(WHEN[k].label)} · {WHEN[k].time}
          </button>
        ))}
      </div>
      <div className="dm-foot">
        <button type="button" tabIndex={tab} className={`dm-go${tap === 'go' ? ' tap' : ''}`} aria-disabled={!ready} onClick={program}>
          {tx(programText(nets.length, ready))}
        </button>
        <p className="dm-hint" aria-live="polite">{user && hint ? t(hint) : ''}</p>
      </div>
    </div>
  )
}

interface PlanningProps { on: boolean; autoOnly: boolean; user: boolean; nets: Platform[]; when: When | null; clock: string; status: Statuses; done: boolean; again: () => void }

function Planning({ on, autoOnly, user, nets, when, clock, status, done, again }: PlanningProps) {
  const shown = NETS.filter(n => nets.includes(n.platform))
  return (
    <div className={`dm-screen dm-plan${on ? ' on' : ''}`} aria-hidden={!on}>
      <p className="dm-bar">{t('Planning')} <span className="dm-clock" aria-hidden="true">{clock}</span></p>
      <p className="dm-day">{when ? t(WHEN[when].label) : ''}</p>
      <ul className="dm-list">
        {shown.map((n, i) => {
          const s = status[n.platform] || 'prog'
          return (
            <li key={n.platform} style={{ animationDelay: `${i * 120}ms` }}>
              <span className="dm-time">{when ? WHEN[when].time : ''}</span>
              <span className="dm-what"><b>{t(DEMO_TITLE)}</b><span className="dm-net"><PlatformLogo platform={n.platform} size={13} />{n.name}</span></span>
              <span className={`dm-st ${s}`}>
                {s === 'ok' && <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>}
                {tx(statusText(s, n.name))}
              </span>
            </li>
          )
        })}
      </ul>
      <div className={`dm-toast${done ? ' on' : ''}`} aria-live={user ? 'polite' : 'off'}>
        {done && <>
          <b>{tx(doneText(shown.map(n => status[n.platform] || 'prog')))}</b>
          {!autoOnly && user && <button type="button" className="dm-again" onClick={again}>{t('Recommencer')}</button>}
        </>}
      </div>
    </div>
  )
}

export default function Demo({ autoOnly = false, keepChoice = false }: { autoOnly?: boolean; keepChoice?: boolean }) {
  const [nets, setNets] = useState<Platform[]>(() => (reduced() ? OPEN : []))
  const [when, setWhen] = useState<When | null>(() => (reduced() ? 'soir' : null))
  const [screen, setScreen] = useState<'compose' | 'planning'>(() => (reduced() ? 'planning' : 'compose'))
  const [status, setStatus] = useState((): Statuses => (reduced() ? finalStatuses(OPEN, NETS) : {}))
  const [clock, setClock] = useState(() => (reduced() ? WHEN.soir.time : ''))
  const [done, setDone] = useState(() => Boolean(reduced()))
  const [tap, setTap] = useState('')            // élément « touché » par la lecture automatique (effet d'onde)
  const [user, setUser] = useState(false)       // le visiteur a pris la main
  const timers = useRef<number[]>([])
  const root = useRef<HTMLDivElement>(null)
  const visible = useRef(false)
  const userRef = useRef(false)

  const clear = () => { timers.current.forEach(clearTimeout); timers.current = [] }
  const at = (ms: number, f: () => void) => { timers.current.push(window.setTimeout(f, ms)) }

  const reset = useCallback(() => {
    clear(); setNets([]); setWhen(null); setScreen('compose'); setStatus({}); setClock(''); setDone(false); setTap('')
  }, [])

  /** Le planning : la publication arrive, l'heure passe, chaque réseau prend son statut final. */
  const run = useCallback((n: Platform[], w: When, offset = 0) => {
    const W = WHEN[w]
    const final = finalStatuses(n, NETS)
    at(offset, () => { setScreen('planning'); setClock(W.before); setStatus(Object.fromEntries(n.map(p => [p, 'prog']))) })
    at(offset + 1500, () => { setClock(W.time); setStatus(Object.fromEntries(n.map(p => [p, 'run']))) })
    n.forEach((p, i) => at(offset + 2200 + i * 550, () => setStatus(s => ({ ...s, [p]: final[p] }))))
    at(offset + 2400 + n.length * 550, () => setDone(true))
  }, [])

  /** Lecture automatique : les gestes d'un utilisateur, en boucle. */
  const autoplay = useCallback(() => {
    const loop = () => {
      reset()
      OPEN.forEach((p, i) => at(700 + i * 550, () => { setTap(p); setNets(s => [...s, p]) }))
      const picked = 700 + OPEN.length * 550
      at(picked + 150, () => { setTap('soir'); setWhen('soir') })
      at(picked + 950, () => setTap('go'))
      run(OPEN, 'soir', picked + 1350)
      at(picked + 1350 + 2400 + OPEN.length * 550 + 3600, () => { if (visible.current) loop() })
    }
    loop()
  }, [reset, run])

  useEffect(() => {
    if (reduced()) return   // état final, sans mouvement
    const el = root.current
    if (!el || !('IntersectionObserver' in window)) { visible.current = true; autoplay(); return clear }
    const io = new IntersectionObserver(([e]) => {
      const was = visible.current
      visible.current = e.isIntersecting
      if (e.isIntersecting && !was && !userRef.current) autoplay()
      if (!e.isIntersecting && !userRef.current) clear()
    }, { threshold: 0.4 })
    io.observe(el)
    return () => { io.disconnect(); clear() }
  }, [autoplay])

  const takeOver = () => {
    if (autoOnly || userRef.current) return
    userRef.current = true; setUser(true)
    if (keepChoice && screen === 'compose') { clear(); setTap('') } else reset()
  }

  const toggle = (p: Platform) => setNets(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])
  const program = () => {
    if (!nets.length || !when) return
    try { sessionStorage.setItem(DEMO_KEY, JSON.stringify({ nets, when })) } catch { /* stockage indisponible */ }
    run(OPEN.filter(p => nets.includes(p)), when)
  }

  return (
    <div ref={root} className={`dm${autoOnly ? ' dm-auto' : ''}`} onPointerDownCapture={takeOver} onKeyDownCapture={takeOver}
         role="group" aria-label={t('Démo : programme une vidéo de démonstration (rien n’est publié)')}>
      <Compose on={screen === 'compose'} autoOnly={autoOnly} user={user} tap={tap} nets={nets} when={when}
               toggle={toggle} setWhen={setWhen} program={program} />
      <Planning on={screen === 'planning'} autoOnly={autoOnly} user={user} nets={nets} when={when} clock={clock}
                status={status} done={done} again={reset} />
    </div>
  )
}
