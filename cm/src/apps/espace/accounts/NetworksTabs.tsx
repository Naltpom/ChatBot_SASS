// Onglets de Mes réseaux : la liste des comptes (/comptes), leurs groupes (/comptes/groupes).
import { NavLink } from 'react-router-dom'
import { t } from '../../../lib/i18n'

export function NetworksTabs() {
  return (
    <nav className="picker-tabs stats-tabs" aria-label={t('Mes réseaux')}>
      <NavLink to="/comptes" end>{t('Comptes')}</NavLink>
      <NavLink to="/comptes/groupes">{t('Groupes')}</NavLink>
    </nav>
  )
}
