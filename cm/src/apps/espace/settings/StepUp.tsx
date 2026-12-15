// Re-vérification (« step-up ») : la session ouverte grâce à « C'est mon appareil » n'a pas franchi le second
// facteur. Certaines actions l'exigent quand même (administration, ajout d'une méthode de vérification) : l'API
// répond 403 `twofa_session_required`. On demande alors la clé d'accès ou le code dans une fenêtre, la session
// devient vérifiée (même session, pas de nouvelle connexion), et l'action est relancée.
//
//   const { guard, dialog } = useStepUp()
//   await guard(() => saveSomething())      // relancée une fois après la vérification
//   return <>{…}{dialog}</>
//
// Fenêtre fermée : `guard` rejette avec StepUpCancelled (rien à afficher, voir `stepUpCancelled`).
import { useCallback, useRef, useState, type ReactNode } from 'react'
import type { ApiError, TwoFAChallenge } from '../../../lib/api'
import { stepUp } from './security-api'
import { TwoFactor } from './TwoFactor'
import { needsStepUp } from '../../../lib/security-logic'
import { t } from '../../../lib/i18n'
import { Sheet } from '../../../ui/ui'

export { needsStepUp }

export class StepUpCancelled extends Error {
  constructor() { super(t('Vérification annulée.')) }
}
export const stepUpCancelled = (e: unknown) => e instanceof StepUpCancelled

type Pending = { challenge: TwoFAChallenge; resolve: () => void; reject: (e: Error) => void }

export function useStepUp(): { guard: <T>(fn: () => Promise<T>) => Promise<T>; verify: () => Promise<void>; dialog: ReactNode } {
  const [pending, setPending] = useState<Pending | null>(null)
  const current = useRef<Pending | null>(null)

  // Plusieurs appels peuvent demander la vérification en même temps (une page qui charge plusieurs listes) :
  // une seule fenêtre, et tous attendent la même réponse.
  const inFlight = useRef<Promise<void> | null>(null)

  /** Demande le second facteur ; résolue quand la session est vérifiée. */
  const verify = useCallback((): Promise<void> => {
    if (inFlight.current) return inFlight.current
    const run = (async () => {
      let challenge: TwoFAChallenge
      try { challenge = await stepUp() }
      catch (e) {
        // Compte sans second facteur : rien à re-vérifier (ne devrait pas arriver après un 403 twofa_session_required).
        if ((e as ApiError).message === 'twofa_setup_required') throw new Error(t('Activez d’abord la vérification en deux étapes.'), { cause: e })
        throw e
      }
      return new Promise<void>((resolve, reject) => {
        const p = { challenge, resolve, reject }
        current.current = p
        setPending(p)
      })
    })().finally(() => { inFlight.current = null })
    inFlight.current = run
    return run
  }, [])

  const guard = useCallback(async <T,>(fn: () => Promise<T>): Promise<T> => {
    try { return await fn() }
    catch (e) {
      if (!needsStepUp(e)) throw e
      await verify()
      return fn()
    }
  }, [verify])

  const close = () => { current.current?.reject(new StepUpCancelled()); current.current = null; setPending(null) }
  const dialog = pending ? (
    <Sheet title={t('Confirmez que c’est vous')} onClose={close} labelledBy="stepup-title">
      <p className="small" style={{ margin: '0 0 12px' }}>{t('Cette action demande votre second facteur, même sur un appareil de confiance.')}</p>
      <TwoFactor challenge={pending.challenge} mode="stepup" onDone={() => { pending.resolve(); current.current = null; setPending(null) }} />
    </Sheet>
  ) : null
  return { guard, verify, dialog }
}
