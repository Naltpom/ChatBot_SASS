// Bouton « Continuer avec Apple » (Sign in with Apple JS, fenêtre surgissante). Même suite que Google :
// POST /api/auth/apple → session ou vérification en deux étapes. À monter seulement si le site a un Services ID
// (`appleWebClientId` de la session) : le script d'Apple se charge au montage.
// - Script autorisé par la CSP de nginx.conf (script-src) ; en fenêtre surgissante, Apple répond par postMessage, sans
//   cadre ni appel réseau de la page.
// - Dessiné ici selon les règles d'Apple (logo, titre autorisé, noir sur thème clair, blanc sur thème sombre) : il suit
//   notre forme de bouton et la langue du site, et s'affiche avant le script, désactivé jusqu'à ce qu'il soit prêt.
import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../../../lib/api'
import { appleLogin } from '../api'
import { appleCancelled, type SignupContext } from '../../../core/socle/sso.ts'
import { Msg } from '../../../ui/ui'
import { getLang, t } from '../../../lib/i18n'
import {
  appleButtonBusy, appleInitConfig, appleScriptUrl, prepareAppleRequest, readAppleResponse, startAppleSignIn,
  type AppleIdAuth, type AppleRequest,
} from './apple-button-logic.ts'
import './apple-button.css'

declare global {
  interface Window { AppleID?: { auth?: AppleIdAuth }; __appleLoading?: Promise<void> }
}

function loadAppleJs(): Promise<void> {
  if (window.AppleID?.auth) return Promise.resolve()
  if (!window.__appleLoading) {
    window.__appleLoading = new Promise((resolve, reject) => {
      const s = document.createElement('script')
      s.src = appleScriptUrl(getLang())
      s.async = true
      s.addEventListener('load', () => (window.AppleID?.auth ? resolve() : reject(new Error('appleid'))))
      s.addEventListener('error', () => { window.__appleLoading = undefined; s.remove(); reject(new Error('appleid')) })
      document.head.append(s)
    })
  }
  return window.__appleLoading
}

function AppleLogo() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <path fill="currentColor" d="M16.37 1.43c0 1.14-.49 2.27-1.18 3.08-.74.9-1.99 1.57-2.99 1.57-.12 0-.23-.02-.3-.03-.01-.06-.04-.22-.04-.39 0-1.15.57-2.27 1.21-2.98.8-.94 2.14-1.64 3.25-1.68.03.13.05.28.05.43zm4.56 15.71c-.03.07-.46 1.58-1.52 3.12-.94 1.34-1.94 2.71-3.43 2.71-1.52 0-1.9-.88-3.63-.88-1.7 0-2.3.91-3.67.91-1.38 0-2.33-1.26-3.43-2.8-1.29-1.82-2.32-4.63-2.32-7.28 0-4.28 2.8-6.55 5.55-6.55 1.45 0 2.68.95 3.6.95.87 0 2.22-1.01 3.9-1.01.61 0 2.89.06 4.37 2.19-.13.09-2.38 1.37-2.38 4.19 0 3.26 2.85 4.42 2.96 4.45z" />
    </svg>
  )
}

export default function AppleButton({ clientId, onResult, signup = false, context, turnstileToken }:
  { clientId: string; onResult: (r: unknown) => void | Promise<void>
    /** Page d'inscription : « S’inscrire avec Apple », sinon « Continuer avec Apple ». */
    signup?: boolean
    /** Contexte d'inscription joint à la connexion, lu par l'API seulement si le compte est créé. */
    context?: SignupContext
    /** Jeton Turnstile de la page s'il est prêt, lu au retour d'Apple ; jamais attendu. */
    turnstileToken?: () => string | null }) {
  const [request, setRequest] = useState<AppleRequest | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const mounted = useRef(false)

  useEffect(() => {
    mounted.current = true
    Promise.all([loadAppleJs(), prepareAppleRequest()])
      .then(([, req]) => { if (mounted.current) setRequest(req) })
      .catch(() => { if (mounted.current) setErr(t('Connexion avec Apple indisponible pour le moment : utilise ton e-mail.')) })
    return () => { mounted.current = false }
  }, [])

  const renew = () => prepareAppleRequest()
    .then(req => { if (mounted.current) setRequest(req) })
    .catch(() => { if (mounted.current) setErr(t('Connexion avec Apple indisponible pour le moment : utilise ton e-mail.')) })

  const onClick = () => {
    const auth = window.AppleID?.auth
    if (!request || !auth || busy) return
    const req = request
    setRequest(null); setErr(''); setBusy(true)
    startAppleSignIn(auth, appleInitConfig(clientId, window.location.origin, req))
      .then(async response => {
        const cred = readAppleResponse(response, req.state)
        if (!cred) {
          if (mounted.current) setErr(t('Réponse d’Apple inattendue : réessaie.'))
          return
        }
        await onResult(await appleLogin(cred.idToken, req.rawNonce, cred.name, cred.code,
          { context, turnstile_token: turnstileToken?.() ?? undefined }))
      })
      .catch((e: unknown) => {
        if (!mounted.current || appleCancelled(e)) return
        // Seul le message de notre API s'adresse à la personne ; celui d'une exception du script d'Apple est technique.
        setErr(e instanceof ApiError && e.message ? e.message : t('Connexion avec Apple impossible : réessaie ou utilise ton e-mail.'))
      })
      .finally(() => {
        if (!mounted.current) return
        setBusy(false)
        renew()
      })
  }

  return (
    <div className="col" style={{ gap: 8 }}>
      <button type="button" className="applebtn" onClick={onClick} disabled={!request || busy}
        aria-busy={appleButtonBusy(request !== null, busy, err)}>
        <AppleLogo />{signup ? t('S’inscrire avec Apple') : t('Continuer avec Apple')}
      </button>
      {err && <Msg kind="err">{err}</Msg>}
    </div>
  )
}
