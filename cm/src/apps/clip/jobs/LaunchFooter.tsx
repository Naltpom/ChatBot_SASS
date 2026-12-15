// Clip Maker : bas de la feuille de lancement, collé en bas de la fenêtre sur un fond plein ; ce qui empêche de lancer
// s'affiche juste au-dessus du bouton.
import type { ReactNode } from 'react'
import { Icon } from '../../../ui/ui'
import { t } from '../../../lib/i18n'

export function LaunchFooter({ disabled, sending, onLaunch, label, reasons = [], children }: {
  disabled: boolean; sending: boolean; onLaunch: () => void; label: string
  /** Raisons du bouton désactivé, déjà traduites. */
  reasons?: string[]
  /** Avancement d'un import, au-dessus du bouton. */
  children?: ReactNode
}) {
  return (
    <div className="pc-sheet-actions">
      {children}
      {reasons.map(r => <span key={r} className="small pc-sheet-reason" role="alert">{r}</span>)}
      <button type="button" className="btn btn-primary btn-block btn-lg" onClick={onLaunch} disabled={disabled}>
        <Icon name="bolt" />{sending ? t('Envoi…') : label}
      </button>
      <span className="tiny muted pc-sheet-foot">{t('Les clips arrivent dans Projets.')}</span>
    </div>
  )
}
