// Demande de confirmation dans l'application, à la place de window.confirm (jamais de fenêtre du navigateur).
//   if (!await confirmDialog({ message: t('Supprimer ce brouillon ?'), confirmLabel: t('Supprimer'), danger: true })) return
// Rendue par <ConfirmHost />, monté une seule fois (shell.tsx) ; même feuille que le reste du site (Sheet) :
// role="alertdialog", focus sur « Annuler » (le bouton sans risque), Échap et clic à côté annulent, focus rendu
// au bouton d'origine à la fermeture. Une nouvelle demande pendant qu'une autre est ouverte annule la première.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Sheet } from './ui'
import { t } from '../lib/i18n'

export type ConfirmOptions = {
  /** Titre court (facultatif) ; sans titre, la question seule fait office de titre. */
  title?: string
  message: ReactNode
  /** Le geste, en un ou deux mots : « Supprimer », « Retirer », « Publier »… */
  confirmLabel: string
  cancelLabel?: string
  /** Geste qui retire ou efface : bouton rouge. */
  danger?: boolean
}
type Ask = ConfirmOptions & { id: number; resolve: (ok: boolean) => void }

let show: ((a: Ask) => void) | null = null
let seq = 0

/** Pose la question ; `true` si la personne confirme, `false` sinon (Annuler, Échap, clic à côté). */
export function confirmDialog(o: ConfirmOptions): Promise<boolean> {
  return new Promise(resolve => {
    if (!show) { resolve(false); return }   // pas d'hôte monté : on ne fait rien plutôt que d'agir sans accord
    show({ ...o, id: ++seq, resolve })
  })
}

export function ConfirmHost() {
  const [ask, setAsk] = useState<Ask | null>(null)
  const current = useRef<Ask | null>(null)
  useEffect(() => {
    show = a => { current.current?.resolve(false); current.current = a; setAsk(a) }
    return () => { current.current?.resolve(false); current.current = null; show = null }
  }, [])
  if (!ask) return null
  const done = (ok: boolean) => {
    ask.resolve(ok)
    if (current.current === ask) { current.current = null; setAsk(null) }
  }
  return <ConfirmSheet key={ask.id} ask={ask} onDone={done} />
}

function ConfirmSheet({ ask, onDone }: { ask: Ask; onDone: (ok: boolean) => void }) {
  const safe = useRef<HTMLButtonElement>(null)
  const id = `confirm-${ask.id}`
  return (
    <Sheet role="alertdialog" className="confirm-sheet" initialFocus={safe} onClose={() => onDone(false)}
           title={ask.title} labelledBy={ask.title ? `${id}-title` : `${id}-msg`} describedBy={ask.title ? `${id}-msg` : undefined}>
      <p id={`${id}-msg`} className={ask.title ? 'confirm-msg' : 'confirm-msg confirm-msg-only'}>{ask.message}</p>
      <div className="confirm-actions">
        <button type="button" className="btn" ref={safe} onClick={() => onDone(false)}>{ask.cancelLabel || t('Annuler')}</button>
        <button type="button" className={ask.danger ? 'btn btn-danger-fill' : 'btn btn-primary'} onClick={() => onDone(true)}>{ask.confirmLabel}</button>
      </div>
    </Sheet>
  )
}
