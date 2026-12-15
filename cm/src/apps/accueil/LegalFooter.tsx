// Pied de page des pages publiques (textes légaux, politique IA, avis, guides) : liens légaux, dont les mentions
// légales, guides, et pages de confidentialité par réseau du registre (legal/platform-legal.ts).
import { Link } from 'react-router-dom'
import { getLang, t } from '../../lib/i18n'
import { localPath } from './public-links'
import { legalPath, PLATFORM_LEGAL } from '../../legal/platform-legal'
import { sectionPath } from './guides/guides'

export default function LegalFooter() {
  return (
    <footer style={{ maxWidth: 760, margin: '0 auto', padding: '0 16px 32px', display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 13 }}>
      <Link to={localPath('/')}>{t('Accueil')}</Link>
      <Link to={localPath('/privacy')}>{t('Confidentialité')}</Link>
      <Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link>
      <Link to={localPath('/mentions-legales')}>{t('Mentions légales')}</Link>
      <Link to={sectionPath('guide', getLang())}>{t('Guides')}</Link>
      <Link to={sectionPath('alternative', getLang())}>{t('Chapote CM face aux autres outils')}</Link>
      <nav aria-label={t('Confidentialité par réseau')} style={{ flexBasis: '100%', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <span className="muted">{t('Confidentialité par réseau')}</span>
        {PLATFORM_LEGAL.map(p => <Link key={p.slug} to={localPath(legalPath(p.slug))}>{p.label}</Link>)}
      </nav>
    </footer>
  )
}
