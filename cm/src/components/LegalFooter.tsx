// Pied de page des pages publiques (textes légaux, politique IA, avis) : liens légaux, dont les mentions légales.
import { Link } from 'react-router-dom'
import { t } from '../i18n'

export default function LegalFooter() {
  return (
    <footer style={{ maxWidth: 760, margin: '0 auto', padding: '0 16px 32px', display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 13 }}>
      <Link to="/">{t('Accueil')}</Link>
      <Link to="/privacy">{t('Confidentialité')}</Link>
      <Link to="/terms">{t('Conditions d’utilisation')}</Link>
      <Link to="/mentions-legales">{t('Mentions légales')}</Link>
    </footer>
  )
}
