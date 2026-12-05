// Bouton « Continuer avec Apple » (Sign in with Apple JS, fenêtre surgissante). Même suite que Google :
// POST /api/auth/apple → session ou vérification en deux étapes. À monter seulement si le site a un Services ID
// (`appleWebClientId` de la session) : le script d'Apple se charge au montage.
// - Script autorisé par la CSP de nginx.conf (script-src) ; en fenêtre surgissante, Apple répond par postMessage, sans
//   cadre ni appel réseau de la page.
// - Dessiné ici selon les règles d'Apple (logo, titre autorisé, noir sur thème clair, blanc sur thème sombre) : il suit
//   notre forme de bouton et la langue du site, et s'affiche avant le script, désactivé jusqu'à ce qu'il soit prêt.
import { useEffect, useRef, useState } from 'react'
import { appleLogin } from '../api'
import { appleCancelled } from '../core/sso.ts'
import { Msg } from './ui'
import { getLang, t } from '../i18n'
import {
  appleInitConfig, appleScriptUrl, prepareAppleRequest, readAppleResponse, type AppleInitConfig, type AppleRequest,
} from './apple-button-logic.ts'
import './apple-button.css'

type AppleIdAuth = {
  init: (config: AppleInitConfig) => void
  signIn: () => Promise<unknown>
}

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

export default function AppleButton({ clientId, onResult, signup = false }:
  { clientId: string; onResult: (r: unknown) => void | Promise<void>
    /** Page d'inscription : « S’inscrire avec Apple », sinon « Continuer avec Apple ». */
    signup?: boolean }) {
  const [request, setRequest] = useState<AppleRequest | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const mounted = useRef(false)

  useEffect(() => {
    mounted.current = true
    Promise.all([loadAppleJs(), prepareAppleRequest()])
      .then(([, req]) => { if (mounted.current) setRequest(req) })
      .catch(() => { if (mounted.current) setErr(t('Connexion avec Apple indisponible pour le moment : utilisez votre e-mail.')) })
    return () => { mounted.current = false }
  }, [])

  const renew = () => prepareAppleRequest()
    .then(req => { if (mounted.current) setRequest(req) })
    .catch(() => { if (mounted.current) setErr(t('Connexion avec Apple indisponible pour le moment : utilisez votre e-mail.')) })

  const onClick = () => {
    const auth = window.AppleID?.auth
    if (!request || !auth || busy) return
    const req = request
    setRequest(null); setErr(''); setBusy(true)
    // Sans attente depuis le clic : Safari bloque une fenêtre ouverte plus tard. Une exception levée ici passe par la
    // même suite que les refus, sinon le bouton resterait désactivé sans message.
    let pending: Promise<unknown>
    try {
      auth.init(appleInitConfig(clientId, window.location.origin, req))
      pending = auth.signIn()
    } catch (e) {
      pending = Promise.reject(e)
    }
    pending
      .then(async response => {
        const cred = readAppleResponse(response, req.state)
        if (!cred) throw new Error(t('Réponse d’Apple inattendue : réessayez.'))
        await onResult(await appleLogin(cred.idToken, req.rawNonce, cred.name, cred.code))
      })
      .catch((e: unknown) => {
        if (!mounted.current || appleCancelled(e)) return
        setErr(e instanceof Error && e.message ? e.message : t('Connexion avec Apple impossible : réessayez ou utilisez votre e-mail.'))
      })
      .finally(() => {
        if (!mounted.current) return
        setBusy(false)
        renew()
      })
  }

  const waiting = !request || busy
  return (
    <div className="col" style={{ gap: 8 }}>
      <button type="button" className="applebtn" onClick={onClick} disabled={waiting} aria-busy={waiting}>
        <AppleLogo />{signup ? t('S’inscrire avec Apple') : t('Continuer avec Apple')}
      </button>
      {err && <Msg kind="err">{err}</Msg>}
    </div>
  )
}
