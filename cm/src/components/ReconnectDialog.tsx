// Fenêtre ouverte depuis une notification « compte à reconnecter » ou « nouvelles permissions » :
// reconnecter tout de suite (connexion chez la plateforme), ou ouvrir la fiche du compte. Compte partagé que la
// personne ne peut pas reconnecter : on dit à qui le demander (comme la fiche du compte), sans bouton qui échouerait.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { PLATFORM_LABEL, startOAuth, type Platform } from '../api'
import { canReconnect, type ManagedAccount } from '../api/comptes'
import { useSession } from '../session'
import { t } from '../i18n'
import { Avatar, Msg, Sheet } from './ui'

export function ReconnectDialog({ platform, accountId, onClose }: { platform: Platform; accountId: number; onClose: () => void }) {
  const { accounts } = useSession()
  const a = accounts.find(x => x.platform === platform && x.id === accountId)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const expired = !!a?.needs_reconnect
  const upgrade = !expired && (a?.missing_scopes?.length ?? 0) > 0
  const can = a ? canReconnect(a as ManagedAccount) : false
  const name = a?.name || PLATFORM_LABEL[platform]
  const go = async () => {
    setBusy(true); setErr('')
    try { window.location.assign((await startOAuth(platform, a?.org_id ?? null)).authorize_url) }
    catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  return (
    <Sheet title={expired ? t('Reconnecter {name}', { name }) : upgrade ? t('Activer les nouvelles permissions') : name} onClose={onClose} labelledBy="reco-title">
      <div className="col" style={{ gap: 14 }}>
        <div className="row-nw" style={{ gap: 12 }}>
          <Avatar src={a?.avatar_url ?? null} name={name} platform={platform} />
          <div className="col" style={{ gap: 0, minWidth: 0 }}>
            <span className="strong ellipsis">{name}</span>
            <span className={`tiny ${expired ? 'status-danger' : upgrade ? 'status-warn' : 'status-ok'}`}>
              {expired ? t('À reconnecter') : upgrade ? t('Nouvelles permissions disponibles') : t('Connecté')}
            </span>
          </div>
        </div>
        <p className="small" style={{ margin: 0 }}>
          {expired ? t('La connexion à {platform} a expiré ou a été retirée : les publications sur ce compte sont en pause jusqu’à la reconnexion.', { platform: PLATFORM_LABEL[platform] })
            : upgrade ? (platform === 'youtube' ? t('Google peut maintenant donner à Chapote l’accès aux commentaires de cette chaîne. Reconnectez-la et acceptez la nouvelle permission : rien d’autre ne change.')
              : platform === 'threads' || platform === 'facebook' ? t('{platform} demande de nouvelles permissions pour ce compte (publication, commentaires, statistiques ou messages). Reconnectez-le et acceptez-les : rien d’autre ne change.', { platform: PLATFORM_LABEL[platform] })
              : t('Instagram peut maintenant donner à Chapote l’accès aux commentaires et aux messages de ce compte. Reconnectez-le et acceptez les nouvelles permissions : rien d’autre ne change.'))
            : t('Ce compte est déjà à jour : rien à faire.')}
        </p>
        {err && <Msg kind="err">{err}</Msg>}
        <div className="col" style={{ gap: 8 }}>
          {(expired || upgrade) && (can ? (
            <button type="button" className="btn btn-primary btn-block" disabled={busy || !a} onClick={go}>
              {expired ? t('Reconnecter maintenant') : t('Activer maintenant')}
            </button>
          ) : <p className="small muted" style={{ margin: 0 }}>{a?.owner ? t('Demandez à {owner} de le reconnecter.', { owner: a.owner }) : t('Demandez au propriétaire de le reconnecter.')}</p>)}
          <Link to={`/comptes?compte=${platform}:${accountId}`} className="btn btn-block" onClick={onClose}>{t('Voir la fiche du compte')}</Link>
        </div>
      </div>
    </Sheet>
  )
}
