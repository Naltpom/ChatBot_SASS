// Bouton « Continuer avec Google » (Google Identity Services, flux ID token).
// Le bouton est dessiné par Google dans un cadre : on lui donne la largeur réelle du conteneur
// (400 px au plus, limite de Google), le thème de l'appareil (clair / sombre), une forme arrondie
// comme nos boutons, et une place réservée pendant le chargement pour éviter tout saut.
// `oneTap` (page de connexion) : Google propose aussi son encart « Se connecter en tant que … » (One Tap) et
// reconnecte tout seul quelqu'un qui s'est déjà connecté avec Google sur ce navigateur. Même ID token, même route
// (/api/auth/google). Encart refermé : Google attend de lui-même avant de le reproposer (rien à gérer ici).
// Après « Se déconnecter », plus de reconnexion automatique sur ce navigateur jusqu'à la prochaine connexion.
// `context` et `turnstileToken` partent avec l'ID token (relevé anti-fraude si le compte est créé) ; `select_by` de
// Google (bouton, One Tap, reconnexion automatique…) est ajouté au contexte.
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { googleLogin } from '../api'
import { signupContext, type SignupContext, type SsoExtras } from '../core/socle/sso.ts'
import { Msg } from './ui'
import { getLang, t } from '../lib/i18n'

type GsiResponse = { credential: string; select_by?: string }

type GsiId = {
  initialize: (config: {
    client_id: string; ux_mode: 'popup'; cancel_on_tap_outside: boolean; itp_support: boolean; auto_select: boolean
    use_fedcm_for_prompt: boolean; callback: (r: GsiResponse) => void
  }) => void
  renderButton: (parent: HTMLElement, options: {
    type: 'standard'; theme: 'outline' | 'filled_black'; size: 'large'; text: string; shape: 'pill'
    logo_alignment: 'center'; width: number; locale: string
  }) => void
  prompt: () => void
  cancel: () => void
  disableAutoSelect: () => void
}

declare global {
  interface Window { google?: { accounts?: { id?: GsiId } }; __gsiLoading?: Promise<void> }
}

function loadGsi(): Promise<void> {
  if (window.google?.accounts?.id) return Promise.resolve()
  if (!window.__gsiLoading) {
    window.__gsiLoading = new Promise((resolve, reject) => {
      const s = document.createElement('script')
      s.src = 'https://accounts.google.com/gsi/client'
      s.async = true
      s.addEventListener('load', () => resolve())
      s.addEventListener('error', () => { window.__gsiLoading = undefined; reject(new Error('gsi')) })
      document.head.append(s)
    })
  }
  return window.__gsiLoading
}

const dark = () => window.matchMedia?.('(prefers-color-scheme: dark)').matches

const NO_AUTO = 'cm.google.no-auto'
/** « Se déconnecter » : Google ne reconnecte plus tout seul ce navigateur (l'encart reste proposé). */
export function forgetGoogleAuto() {
  try { localStorage.setItem(NO_AUTO, '1') } catch { /* stockage indisponible */ }
  try { window.google?.accounts?.id?.disableAutoSelect?.() } catch { /* script pas chargé */ }
}
/** Connexion réussie : la reconnexion automatique par Google redevient possible. */
export function allowGoogleAuto() {
  try { localStorage.removeItem(NO_AUTO) } catch { /* stockage indisponible */ }
}
const autoAllowed = () => { try { return localStorage.getItem(NO_AUTO) !== '1' } catch { return false } }

function extrasFor(r: GsiResponse, context?: SignupContext, turnstileToken?: () => string | null): SsoExtras {
  const token = turnstileToken?.()
  return {
    ...(context ? { context: signupContext(context.origin, { tz: context.tz, langs: context.langs, selectBy: r.select_by }) } : {}),
    ...(token ? { turnstile_token: token } : {}),
  }
}

export default function GoogleButton({ clientId, onResult, onCredential, text = 'continue_with', oneTap = false, context, turnstileToken }:
  { clientId: string; onResult?: (r: unknown) => void | Promise<void>
    /** Mode « preuve » : reçoit l'ID token Google au lieu de connecter le compte. */
    onCredential?: (credential: string) => void | Promise<void>
    text?: 'continue_with' | 'signup_with' | 'signin_with'
    /** Encart One Tap et reconnexion automatique (page de connexion seulement). */
    oneTap?: boolean
    /** Contexte d'inscription joint à la connexion, lu par l'API seulement si le compte est créé. */
    context?: SignupContext
    /** Jeton Turnstile de la page s'il est prêt, lu au moment de la réponse de Google ; jamais attendu. */
    turnstileToken?: () => string | null }) {
  const wrap = useRef<HTMLDivElement>(null)
  const slot = useRef<HTMLDivElement>(null)
  const [ready, setReady] = useState(false)
  const [err, setErr] = useState('')
  const cb = useRef(onResult)
  useLayoutEffect(() => { cb.current = onResult })
  const credCb = useRef(onCredential)
  useLayoutEffect(() => { credCb.current = onCredential })
  const ctx = useRef(context)
  useLayoutEffect(() => { ctx.current = context })
  const tokenFn = useRef(turnstileToken)
  useLayoutEffect(() => { tokenFn.current = turnstileToken })

  useEffect(() => {
    let alive = true
    let lastWidth = 0
    const render = () => {
      if (!alive || !window.google?.accounts?.id || !slot.current || !wrap.current) return
      const width = Math.max(220, Math.min(400, Math.floor(wrap.current.clientWidth)))
      if (width === lastWidth) return
      lastWidth = width
      slot.current.innerHTML = ''
      window.google.accounts.id.renderButton(slot.current, {
        type: 'standard', theme: dark() ? 'filled_black' : 'outline', size: 'large', text,
        shape: 'pill', logo_alignment: 'center', width, locale: getLang(),
      })
      setReady(true)
    }
    loadGsi().then(() => {
      if (!alive) return
      const id = window.google?.accounts?.id
      if (!id) throw new Error('gsi')
      id.initialize({
        client_id: clientId,
        ux_mode: 'popup',
        cancel_on_tap_outside: true,
        itp_support: true,
        auto_select: oneTap && autoAllowed(),
        use_fedcm_for_prompt: true,
        callback: async (r: GsiResponse) => {
          setErr('')
          try {
            if (credCb.current) await credCb.current(r.credential)
            else await cb.current?.(await googleLogin(r.credential, extrasFor(r, ctx.current, tokenFn.current)))
          } catch (e) { setErr((e as Error).message) }
        },
      })
      render()
      if (oneTap) id.prompt()
    }).catch(() => alive && setErr(t('Connexion Google indisponible pour le moment : utilise ton e-mail.')))
    const ro = new ResizeObserver(() => render())
    if (wrap.current) ro.observe(wrap.current)
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
    const onScheme = () => { lastWidth = 0; render() }
    mq?.addEventListener?.('change', onScheme)
    return () => {
      alive = false; ro.disconnect(); mq?.removeEventListener?.('change', onScheme)
      if (oneTap) try { window.google?.accounts?.id?.cancel?.() } catch { /* rien */ }
    }
  }, [clientId, text, oneTap])

  return (
    <div className="col" style={{ gap: 8 }}>
      <div ref={wrap} className={`gbtn${ready ? '' : ' loading'}`} aria-busy={!ready}>
        <div ref={slot} style={{ display: 'flex', justifyContent: 'center', width: '100%', colorScheme: 'normal' }} />
      </div>
      {err && <Msg kind="err">{err}</Msg>}
    </div>
  )
}
