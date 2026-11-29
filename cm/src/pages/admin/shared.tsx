// Pièces communes des pages d'administration : l'accès (superadmin, re-vérification), l'en-tête et la bulle
// « Enregistré ». Toute lecture ou écriture passe par `useAdmin()` : si l'API répond 403 `twofa_session_required`
// (session ouverte par un appareil de confiance, sans second facteur), la fenêtre de re-vérification commune
// (components/StepUp.tsx) s'ouvre, puis l'appel est rejoué. Une seule fenêtre à la fois, même si plusieurs appels
// la demandent.
import { createContext, useContext, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '../../api'
import { useStepUp } from '../../components/StepUp'
import { Icon } from '../../components/ui'
import { t } from '../../i18n'
import '../../admin.css'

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

/** En-tête d'une page d'administration (sur téléphone, le titre est déjà dans la barre du haut). */
export function AdminHead({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="page-head"><div><h1>{title}</h1>{children && <p>{children}</p>}</div>{action}</div>
}

/** Lien de retour vers le tableau de bord, sur ordinateur (sur téléphone : la flèche de la barre du haut). */
export function BackToAdmin() {
  return <Link to="/admin" className="small only-desktop row-nw" style={{ gap: 4 }}><Icon name="left" size={16} />{t('Administration')}</Link>
}
