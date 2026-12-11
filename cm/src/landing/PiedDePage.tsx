// Pied de page de l'accueil : pages vitrine, guides, pages légales de cm et une page de confidentialité par réseau
// (registre platform-legal).
import { Link } from 'react-router-dom'
import { BrandMark } from '../components/ui'
import { POST_KINDS_PAGE } from '../core/post-kinds-page.ts'
import { legalPath, PLATFORM_LEGAL } from '../legal/platform-legal'
import { sectionPath } from '../guides/guides'
import { getLang, t } from '../i18n'
import './pied-de-page.css'

export default function PiedDePage({ chapote, feedback }: { chapote: string; feedback: string }) {
  return (
    <footer className="lp-foot">
      <div className="lp-wrap lp-foot-in">
        <div>
          <p className="lp-foot-brand"><BrandMark size={24} />Chapote CM</p>
          <p>{t('Planification et publication sur tous tes comptes, statistiques et commentaires là où le réseau les ouvre.')}</p>
        </div>
        <div>
          <h2>Chapote</h2>
          <ul>
            <li><a href={chapote}>chapote.fr</a></li>
            <li><Link to="/fonctionnalites">{t('Fonctionnalités par réseau')}</Link></li>
            <li><Link to="/vision">{t('Les réseaux qui arrivent')}</Link></li>
            <li><Link to="/connecteur-mcp">{t('Connecteur MCP pour assistants IA')}</Link></li>
            <li><Link to={POST_KINDS_PAGE}>{t('Types de publication et règles par réseau')}</Link></li>
            <li><Link to={sectionPath('guide', getLang())}>{t('Guides pour programmer tes publications')}</Link></li>
            <li><Link to={sectionPath('alternative', getLang())}>{t('Chapote CM face aux autres outils')}</Link></li>
            <li><Link to="/connexion">{t('Se connecter')}</Link></li>
            <li><Link to={feedback}>{t('Donner mon avis')}</Link></li>
          </ul>
        </div>
        <div>
          <h2>{t('Légal')}</h2>
          <ul>
            <li><Link to="/privacy">{t('Confidentialité')}</Link></li>
            <li><Link to="/terms">{t('Conditions d’utilisation')}</Link></li>
            <li><Link to="/mentions-legales">{t('Mentions légales')}</Link></li>
          </ul>
        </div>
        <div>
          <h2>{t('Confidentialité par réseau')}</h2>
          <ul className="lp-foot-cols">
            {PLATFORM_LEGAL.map(p => <li key={p.slug}><Link to={legalPath(p.slug)}>{p.label}</Link></li>)}
          </ul>
        </div>
      </div>
    </footer>
  )
}
