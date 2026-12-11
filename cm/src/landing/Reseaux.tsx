// Réseaux de l'accueil : chacun avec son état du jour (plateformes-logic), le détail étant sur /fonctionnalites.
import { Link } from 'react-router-dom'
import { PlatformLogo } from '../components/PlatformLogo'
import { t } from '../i18n'
import type { NetworkState } from './plateformes-logic.ts'

export default function Reseaux({ networks }: { networks: readonly NetworkState[] }) {
  return (
    <section id="reseaux" className="lp-sec" aria-labelledby="lp-reseaux">
      <div className="lp-wrap">
        <h2 id="lp-reseaux">{t('{n} réseaux, chacun à son état du jour', { n: networks.length })}</h2>
        <p className="lp-sub">{t('Ce que chaque réseau permet aujourd’hui. Quand une plateforme valide Chapote CM, son état change ici.')}</p>
        <ul className="lp-nets lp-rv">
          {networks.map(n => (
            <li key={n.platform} data-acces={n.access}>
              <b className="lp-net-name"><PlatformLogo platform={n.platform} size={22} />{n.name}</b>
              <span className="lp-net-etat">{t(n.badge)}</span>
              {n.detail && <small>{t(n.detail)}</small>}
            </li>
          ))}
        </ul>
        <Link className="lp-link lp-nets-more" to="/fonctionnalites">
          {t('Le détail par réseau et par fonctionnalité')}<span aria-hidden="true" className="lp-arrow">→</span>
        </Link>
      </div>
    </section>
  )
}
