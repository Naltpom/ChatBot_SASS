// Pied de page des pages publiques (textes légaux, politique IA, avis) : liens légaux, dont les mentions légales, et
// pages de confidentialité par réseau du registre (legal/platform-legal.ts).
import { Link } from 'react-router-dom'
import { t } from '../i18n'
import { legalPath, PLATFORM_LEGAL } from '../legal/platform-legal'

export default function LegalFooter() {
  return (
    <footer style={{ maxWidth: 760, margin: '0 auto', padding: '0 16px 32px', display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 13 }}>
      <Link to="/">{t('Accueil')}</Link>
      <Link to="/privacy">{t('Confidentialité')}</Link>
      <Link to="/terms">{t('Conditions d’utilisation')}</Link>
      <Link to="/mentions-legales">{t('Mentions légales')}</Link>
      <nav aria-label={t('Confidentialité par réseau')} style={{ flexBasis: '100%', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <span className="muted">{t('Confidentialité par réseau')}</span>
        {PLATFORM_LEGAL.map(p => <Link key={p.slug} to={legalPath(p.slug)}>{p.label}</Link>)}
      </nav>
    </footer>
  )
}
