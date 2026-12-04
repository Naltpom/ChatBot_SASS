// Onglets de Stats (ancien Accueil fusionné dedans) : vue d'ensemble, liste de toutes les vidéos, écoutes des podcasts.
import { NavLink } from 'react-router-dom'
import { t } from '../i18n'

export function StatsTabs() {
  return (
    <nav className="picker-tabs stats-tabs" aria-label={t('Statistiques')}>
      <NavLink to="/stats" end>{t('Vue d’ensemble')}</NavLink>
      <NavLink to="/videos">{t('Vidéos')}</NavLink>
      <NavLink to="/stats/podcasts">{t('Podcasts')}</NavLink>
    </nav>
  )
}
