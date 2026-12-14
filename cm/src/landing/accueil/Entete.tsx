import { Link } from 'react-router-dom'
import LangSwitch from '../../components/LangSwitch'
import { BrandMark } from '../../components/ui'
import { t } from '../../i18n'
import { localPath } from '../../public-links'
import Inscription from './Inscription'

export default function Entete() {
  return (
    <header className="tr-entete">
      <div className="tr-wrap tr-entete-in">
        <Link to={localPath('/')} className="tr-marque" aria-label={t('Chapote CM, accueil')}><BrandMark size={30} /><span>Chapote CM</span></Link>
        <nav className="tr-nav" aria-label={t('Sections')}>
          <a href="#reseaux">{t('Réseaux')}</a>
          <a href="#fonctions">{t('Fonctionnalités')}</a>
          <a href="#questions">{t('Questions')}</a>
        </nav>
        <LangSwitch className="tr-connexion" />
        <Link to={localPath('/connexion')} className="tr-connexion tr-visiteur">{t('Se connecter')}</Link>
        <Inscription compact />
      </div>
    </header>
  )
}
