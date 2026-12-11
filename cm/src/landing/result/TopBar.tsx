// En-tête collant : le bouton d'inscription n'y apparaît qu'une fois celui du héros sorti de l'écran, pour qu'il n'y
// ait jamais deux boutons pleins à la fois. Sur un écran étroit, « Se connecter » lui laisse alors la place.
import { Link } from 'react-router-dom'
import { BrandMark } from '../../components/ui'
import { t } from '../../i18n'

export default function TopBar({ cta, ctaOn }: { cta: string; ctaOn: boolean }) {
  return (
    <header className={`lp-top lr-top${ctaOn ? ' cta-on' : ''}`}>
      <div className="lp-wrap lp-top-row lr-zone">
        <Link to="/" className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
        <nav className="lp-nav" aria-label={t('Sections')}>
          <a href="#etapes">{t('Comment ça marche')}</a><a href="#reseaux">{t('Réseaux')}</a>
          <a href="#produit">{t('Fonctionnalités')}</a><a href="#faq">{t('Questions')}</a>
        </nav>
        <span className="lr-grow" />
        <Link to="/connexion" className="lp-login">{t('Se connecter')}</Link>
        <Link to="/inscription" className="lr-top-cta" aria-hidden={!ctaOn} tabIndex={ctaOn ? 0 : -1}>{cta}</Link>
      </div>
    </header>
  )
}
