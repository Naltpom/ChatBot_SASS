// État vide commun « aucun compte connecté » : dit à quoi sert la page et propose l'action suivante (connecter un
// compte ; d'abord voir l'invitation reçue s'il y en a une).
// `useNoAccount` ne vaut vrai qu'une fois la liste des comptes lue (sinon la page clignoterait à l'ouverture).
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Empty, Icon, Msg, type IconName } from '../../../ui/ui'
import { useSession } from '../../../lib/session'
import { t } from '../../../lib/i18n'

export function useNoAccount(): boolean {
  const { accounts, accountsReady } = useSession()
  return accountsReady && accounts.length === 0
}

export function NoAccount({ title, icon, children }: { title: string; icon: IconName; children: ReactNode }) {
  // Invitation en attente (collaborateur, client) : l'accepter d'abord, connecter ses propres comptes ensuite.
  const { invitations } = useSession()
  return (
    <Empty title={title} icon={icon}>
      {invitations > 0 && <Msg kind="info">{invitations > 1 ? t('{n} invitations vous attendent', { n: invitations }) : t('Une invitation vous attend')}</Msg>}
      <p style={{ margin: '0 0 14px' }}>{children}</p>
      <div className="row" style={{ gap: 8, justifyContent: 'center' }}>
        {invitations > 0 && <Link className="btn btn-primary" to="/partage">{t('Voir dans Partage')}</Link>}
        <Link className={invitations > 0 ? 'btn' : 'btn btn-primary'} to="/comptes"><Icon name="plus" size={16} />{t('Connecter un compte')}</Link>
      </div>
    </Empty>
  )
}
