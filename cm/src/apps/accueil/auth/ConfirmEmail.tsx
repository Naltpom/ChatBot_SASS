// Lien du mail de confirmation d'une inscription faite depuis cm : /confirmer-email?token=…, ouvert connecté ou non,
// et pendant la liste d'attente.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { requestEmailVerification } from '../../../lib/api'
import { confirmEmail } from '../api'
import { Msg } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import AuthLayout from './AuthLayout'
import { t } from '../../../lib/i18n'
import { confirmFailure, confirmNext, initialConfirmToken, stripConfirmToken, type ConfirmFailure } from './confirm-email-logic'

type State = 'missing' | 'pending' | 'done' | ConfirmFailure

export default function ConfirmEmail() {
  const [token] = useState(initialConfirmToken)
  const { me, launch, refresh } = useSession()
  const signedIn = !!me
  const [state, setState] = useState<State>(token ? 'pending' : 'missing')
  const [attempt, setAttempt] = useState(0)

  // Page atteinte sans rechargement avec le jeton dans l'adresse : retiré ici (à l'ouverture du site, main.tsx l'a fait).
  useEffect(() => { stripConfirmToken(window.location, window.history) }, [])

  useEffect(() => {
    if (!token) return
    let cancelled = false
    // Confirmation idempotente côté API : un second appel (mode strict de React) est sans effet.
    confirmEmail(token)
      .then(() => { if (!cancelled) { setState('done'); if (signedIn) refresh().catch(() => { /* relu au prochain chargement */ }) } })
      .catch((e: unknown) => { if (!cancelled) setState(confirmFailure(e)) })
    return () => { cancelled = true }
  }, [token, attempt, signedIn, refresh])

  const retry = () => { setState('pending'); setAttempt(n => n + 1) }

  return (
    <AuthLayout>
      <div className="col" style={{ gap: 6 }}>
        <h1>{t('Confirmer mon adresse e-mail')}</h1>
      </div>
      {state === 'pending' && <p className="muted" role="status">{t('Confirmation en cours…')}</p>}
      {state === 'done' && <Done next={confirmNext(!!me, launch?.access)} />}
      {state === 'missing' && <Msg kind="err">{t('Ce lien est incomplet : ouvre le lien du mail en entier, ou copie-le dans la barre d’adresse.')}</Msg>}
      {state === 'unavailable' && (
        <div className="col" style={{ gap: 14 }}>
          <Msg kind="err">{t('Le serveur ne répond pas. Réessaie dans un instant.')}</Msg>
          <button type="button" className="btn btn-primary btn-block" onClick={retry}>{t('Réessayer')}</button>
        </div>
      )}
      {state === 'invalid' && <Invalid />}
    </AuthLayout>
  )
}

function Done({ next }: { next: ReturnType<typeof confirmNext> }) {
  return (
    <div className="col" style={{ gap: 14 }}>
      <Msg kind="ok">{t('C’est fait : ton adresse e-mail est confirmée.')}</Msg>
      {next === 'login' && <Link to="/connexion" className="btn btn-primary btn-block">{t('Se connecter')}</Link>}
      {next === 'waitlist' && <Link to="/" className="btn btn-primary btn-block">{t('Voir ma place sur la liste d’attente')}</Link>}
      {next === 'planning' && <Link to="/planning" className="btn btn-primary btn-block">{t('Ouvrir le planning')}</Link>}
    </div>
  )
}

/** Lien invalide ou expiré : un nouveau lien se demande connecté (POST /api/auth/verify-email/request). */
function Invalid() {
  const { me } = useSession()
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const resend = async () => {
    setBusy(true); setErr('')
    try { await requestEmailVerification(); setSent(true) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  if (me?.email_verified) return <Msg kind="ok">{t('Ton adresse e-mail est déjà confirmée.')}</Msg>
  return (
    <div className="col" style={{ gap: 14 }}>
      <Msg kind="err">{t('Ce lien de confirmation n’est plus valable (expiré, déjà remplacé, ou adresse changée depuis).')}</Msg>
      {!me ? (
        <>
          <p className="muted small">{t('Connecte-toi pour recevoir un nouveau lien.')}</p>
          <Link to="/connexion" className="btn btn-primary btn-block">{t('Se connecter')}</Link>
        </>
      ) : sent ? (
        <Msg kind="ok">{t('Nouveau lien envoyé à {email}. Pense à regarder les indésirables.', { email: me.email })}</Msg>
      ) : (
        <>
          {err && <Msg kind="err">{err}</Msg>}
          <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={resend}>
            {busy ? <><span className="spin" aria-hidden="true" />{t('Envoi…')}</> : t('Renvoyer le lien de confirmation')}
          </button>
        </>
      )}
    </div>
  )
}
