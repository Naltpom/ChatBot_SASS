// Accès aux écrans réservés aux superadmins : toute lecture ou écriture passe par `useAdmin()`. Si l'API répond 403
// `twofa_session_required` (session ouverte par un appareil de confiance, sans second facteur), la fenêtre de
// re-vérification commune (./StepUp.tsx) s'ouvre, puis l'appel est rejoué. Une seule fenêtre à la fois, même si
// plusieurs appels la demandent.
import { createContext, useContext, type ReactNode } from 'react'
import { ApiError } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { useStepUp } from './StepUp'

type Run = <T>(fn: () => Promise<T>) => Promise<T>
const Ctx = createContext<Run>(fn => fn())
/** Appel de l'API d'administration, avec re-vérification si l'API la demande. */
export const useAdmin = () => useContext(Ctx)

export const needsSetup = (e: unknown) => e instanceof ApiError && e.message === 'twofa_setup_required'

/** Message d'une erreur de l'administration, en clair. */
export function errorText(e: unknown): string {
  if (needsSetup(e)) return t('L’administration demande la vérification en deux étapes : activez-la dans Réglages → Sécurité et connexion.')
  return (e as Error)?.message || t('Erreur')
}

export function AdminGate({ children }: { children: ReactNode }) {
  const { guard, dialog } = useStepUp()
  return (
    <Ctx.Provider value={guard}>
      {children}
      {dialog}
    </Ctx.Provider>
  )
}
