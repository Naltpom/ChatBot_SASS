// Fenêtre de re-vérification (« step-up ») de l'espace connecté : montée par <Protected> (App.tsx), elle
// s'enregistre auprès d'utils/stepUp.ts. Un appel refusé en `twofa_session_required` l'ouvre : code de
// l'application d'authentification, passkey ou code de secours (même étape que la connexion, TwoFAStep),
// puis l'appel est relancé. `twofa_setup_required` : explique où activer la double authentification.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { LoginChallenge } from '../types/auth'
import { Modal } from '../ui'
import { errMsg } from '../utils/errors'
import { setStepUpHandler, type StepUpReason } from '../utils/stepUp'
import { TwoFAStep } from '../pages/Login'

type Pending = { reason: StepUpReason; resolve: () => void; reject: (e: Error) => void }

const cancelled = () => new Error('step-up cancelled')

export default function StepUpHost() {
  const [pending, setPending] = useState<Pending | null>(null)
  const [challenge, setChallenge] = useState<LoginChallenge | null>(null)
  const [error, setError] = useState('')
  const current = useRef<Pending | null>(null)

  useEffect(() => {
    const unregister = setStepUpHandler(reason => new Promise<void>((resolve, reject) => {
      // Une fenêtre déjà ouverte : la nouvelle demande la remplace (l'ancienne est annulée).
      current.current?.reject(cancelled())
      const p = { reason, resolve, reject }
      current.current = p
      setPending(p)
      setChallenge(null)
      setError('')
    }))
    return () => { unregister(); current.current?.reject(cancelled()); current.current = null }
  }, [])

  // Défi de re-vérification de la session courante (même réponse que la connexion).
  useEffect(() => {
    if (pending?.reason !== 'twofa_session_required') return
    let alive = true
    api<LoginChallenge>('/api/auth/2fa/step-up', { method: 'POST' })
      .then(c => { if (alive) setChallenge(c) })
      .catch(e => { if (alive) setError(errMsg(e, 'Vérification impossible pour le moment. Réessayez.')) })
    return () => { alive = false }
  }, [pending])

  if (!pending) return null
  const close = () => { pending.reject(cancelled()); current.current = null; setPending(null) }
  const done = () => { pending.resolve(); current.current = null; setPending(null) }

  if (pending.reason === 'twofa_setup_required') {
    return (
      <Modal title="Activez la double authentification" onClose={close}>
        <p className="muted" style={{ fontSize: 13.5, lineHeight: 1.6, margin: '10px 0 18px' }}>
          L’administration exige un second facteur : une application d’authentification ou une passkey.
          Configurez-en un dans votre profil, puis revenez ici.
        </p>
        <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
          <button type="button" className="btn" onClick={close}>Fermer</button>
          <Link to="/app/profile" className="btn btn-primary" style={{ textDecoration: 'none' }} onClick={close}>
            Configurer la double authentification →
          </Link>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title="Confirmez que c’est vous" onClose={close}>
      <p className="muted" style={{ fontSize: 13.5, lineHeight: 1.6, margin: '10px 0 18px' }}>
        Cette action demande votre second facteur, même sur un appareil de confiance.
      </p>
      {challenge
        ? <TwoFAStep challenge={challenge} heading={false} cancelLabel="Annuler" onCancel={close} onSuccess={done} />
        : error
          ? (
            <>
              <div role="alert" className="muted" style={{ fontSize: 13.5, marginBottom: 16 }}>{error}</div>
              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="button" className="btn" onClick={close}>Fermer</button>
              </div>
            </>
          )
          : <div className="muted" style={{ fontSize: 13.5 }}>Chargement…</div>}
    </Modal>
  )
}
