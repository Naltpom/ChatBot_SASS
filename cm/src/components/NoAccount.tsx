// État vide commun « aucun compte connecté » : dit à quoi sert la page et propose l'action suivante (connecter un compte).
// `useNoAccount` ne vaut vrai qu'une fois la liste des comptes lue (sinon la page clignoterait à l'ouverture).
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Empty, Icon, type IconName } from './ui'
import { useSession } from '../session'
import { t } from '../i18n'

export function useNoAccount(): boolean {
  const { accounts, accountsReady } = useSession()
  return accountsReady && accounts.length === 0
}

export function NoAccount({ title, icon, children }: { title: string; icon: IconName; children: ReactNode }) {
  return (
    <Empty title={title} icon={icon}>
      <p style={{ margin: '0 0 14px' }}>{children}</p>
      <Link className="btn btn-primary" to="/comptes"><Icon name="plus" size={16} />{t('Connecter un compte')}</Link>
    </Empty>
  )
}
