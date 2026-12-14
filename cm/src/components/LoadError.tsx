import { useState } from 'react'
import { t } from '../lib/i18n'

/** Lecture indispensable en échec (réseau, serveur en panne) : message et « Réessayer », sans déconnecter. */
export function LoadError({ onRetry }: { onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const retry = () => { setBusy(true); onRetry().finally(() => setBusy(false)) }
  return (
    <div className="card col" role="alert" style={{ gap: 10, alignItems: 'flex-start' }}>
      <h2 style={{ margin: 0 }}>{t('Chargement impossible')}</h2>
      <p className="small muted" style={{ margin: 0 }}>{t('Chapote CM ne répond pas pour le moment. Vérifiez votre connexion puis réessayez.')}</p>
      <button type="button" className="btn btn-primary" disabled={busy} aria-busy={busy} onClick={retry}>{t('Réessayer')}</button>
    </div>
  )
}
