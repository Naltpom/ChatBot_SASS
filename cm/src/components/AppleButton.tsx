// Bouton « Continuer avec Apple » (Sign in with Apple JS, fenêtre surgissante), à côté de Google sur les pages de
// connexion et d'inscription ; utile aussi à l'app installée depuis Safari (PWA iOS). Même suite que Google
// (POST /api/auth/apple → session ou vérification en deux étapes). Contrat avec le serveur : core/sso.ts.
// - Script d'Apple chargé seulement quand le bouton s'affiche (pas sur les autres pages), autorisé par la CSP de
//   nginx.conf (appleid.cdn-apple.com).
// - La fenêtre d'Apple doit s'ouvrir PENDANT le clic (Safari bloque une fenêtre ouverte après une attente) : le
//   nonce et son SHA-256 sont donc préparés d'avance, un neuf après chaque essai (usage unique).
// - Bouton dessiné ici selon les règles d'Apple (logo, « Continuer avec Apple », noir ou blanc selon le thème) :
//   il suit notre forme de bouton et la langue du site, et n'attend pas le script pour s'afficher.
import { useEffect, useRef, useState } from 'react'
import { appleLogin } from '../api'
import { appleCancelled, appleFullName, toHex } from '../core/sso.ts'
import { Msg } from './ui'
import { getLang, t } from '../i18n'

declare global {
  interface Window { AppleID?: any; __appleLoading?: Promise<void> }
}

// Adresse de retour déclarée chez Apple (Services ID). En fenêtre surgissante, Apple répond par postMessage à cette
// origine sans quitter la page : la page de connexion suffit, inscription comprise.
const REDIRECT_PATH = '/connexion'

function loadAppleJs(): Promise<void> {
  if (window.AppleID?.auth) return Promise.resolve()
  if (!window.__appleLoading) {
    window.__appleLoading = new Promise((resolve, reject) => {
      const s = document.createElement('script')
      s.src = `https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/${getLang() === 'en' ? 'en_US' : 'fr_FR'}/appleid.auth.js`
      s.async = true
      s.onload = () => resolve()
      s.onerror = () => { window.__appleLoading = undefined; reject(new Error('appleid')) }
      document.head.appendChild(s)
    })
  }
  return window.__appleLoading
}

/** Nonce brut (gardé ici, envoyé à notre serveur) et son SHA-256 (donné à Apple, recopié dans le jeton). */
async function freshNonce(): Promise<{ raw: string; hashed: string }> {
  const raw = toHex(crypto.getRandomValues(new Uint8Array(32)))
  const hashed = toHex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw))))
  return { raw, hashed }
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
    /** Page d'inscription : « S’inscrire avec Apple » (titre autorisé par Apple), sinon « Continuer avec Apple ». */
    signup?: boolean }) {
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const nonce = useRef<{ raw: string; hashed: string } | null>(null)
  const alive = useRef(true)

  const prepare = () => freshNonce().then(n => { if (alive.current) { nonce.current = n; setReady(!!window.AppleID?.auth) } })

  useEffect(() => {
    alive.current = true
    loadAppleJs().then(prepare).catch(() => alive.current && setErr(t('Connexion avec Apple indisponible pour le moment : utilisez votre e-mail.')))
    return () => { alive.current = false }
  }, [])

  const onClick = () => {
    const n = nonce.current
    if (!n || !window.AppleID?.auth || busy) return
    nonce.current = null
    const state = toHex(crypto.getRandomValues(new Uint8Array(16)))
    setErr(''); setBusy(true)
    window.AppleID.auth.init({ clientId, scope: 'name email', redirectURI: window.location.origin + REDIRECT_PATH, state, nonce: n.hashed, usePopup: true })
    // Appelé sans attente depuis le clic : la fenêtre d'Apple s'ouvre tout de suite.
    window.AppleID.auth.signIn()
      .then(async (r: { authorization?: { id_token?: string; code?: string; state?: string }; user?: { name?: { firstName?: string; lastName?: string } } }) => {
        if (!r?.authorization?.id_token || r.authorization.state !== state) throw new Error(t('Réponse d’Apple inattendue : réessayez.'))
        // Le nom n'arrive qu'à la toute première autorisation : transmis pour nommer le compte créé.
        const name = appleFullName(r.user?.name?.firstName, r.user?.name?.lastName)
        // Le code d'autorisation sert au serveur à révoquer l'accès chez Apple si le compte est supprimé.
        await onResult(await appleLogin(r.authorization.id_token, n.raw, name, r.authorization.code))
      })
      .catch((e: unknown) => {
        if (!alive.current || appleCancelled(e)) return
        setErr((e as Error)?.message || t('Connexion avec Apple impossible : réessayez ou utilisez votre e-mail.'))
      })
      .finally(() => { if (alive.current) { setBusy(false); prepare() } })
  }

  return (
    <div className="col" style={{ gap: 8 }}>
      <button type="button" className="applebtn" onClick={onClick} disabled={!ready || busy} aria-busy={!ready || busy}>
        <AppleLogo />{signup ? t('S’inscrire avec Apple') : t('Continuer avec Apple')}
      </button>
      {err && <Msg kind="err">{err}</Msg>}
    </div>
  )
}
