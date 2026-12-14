// Onglets de Stats : vue d'ensemble, liste de toutes les vidéos.
import { NavLink } from 'react-router-dom'
import { t } from '../../../lib/i18n'

export function StatsTabs() {
  return (
    <nav className="picker-tabs stats-tabs" aria-label={t('Statistiques')}>
      <NavLink to="/stats" end>{t('Vue d’ensemble')}</NavLink>
      <NavLink to="/videos">{t('Vidéos')}</NavLink>
    </nav>
  )
}
