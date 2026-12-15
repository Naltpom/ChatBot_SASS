// Pied de page de l'accueil : pages vitrine, guides, pages légales de cm et une page de confidentialité par réseau
// (registre platform-legal).
import { Link } from 'react-router-dom'
import { BrandMark } from '../../../ui/ui'
import { POST_KINDS_PAGE } from '../../../core/socle/post-kinds-page.ts'
import { legalPath, PLATFORM_LEGAL } from '../../../legal/platform-legal'
import { sectionPath } from '../guides'
import { getLang, t } from '../../../lib/i18n'
import { localPath } from '../public-links'
import './footer.css'

export default function Footer({ chapote, feedback }: { chapote: string; feedback: string }) {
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
            <li><Link to={localPath('/fonctionnalites')}>{t('Fonctionnalités par réseau')}</Link></li>
            <li><Link to={localPath('/vision')}>{t('Les réseaux qui arrivent')}</Link></li>
            <li><Link to={localPath('/connecteur-mcp')}>{t('Connecteur MCP pour assistants IA')}</Link></li>
            <li><Link to={localPath(POST_KINDS_PAGE)}>{t('Types de publication et règles par réseau')}</Link></li>
            <li><Link to={sectionPath('guide', getLang())}>{t('Guides pour programmer tes publications')}</Link></li>
            <li><Link to={sectionPath('alternative', getLang())}>{t('Chapote CM face aux autres outils')}</Link></li>
            <li><Link to={localPath('/connexion')}>{t('Se connecter')}</Link></li>
            <li><Link to={localPath(feedback)}>{t('Donner mon avis')}</Link></li>
          </ul>
        </div>
        <div>
          <h2>{t('Légal')}</h2>
          <ul>
            <li><Link to={localPath('/privacy')}>{t('Confidentialité')}</Link></li>
            <li><Link to={localPath('/terms')}>{t('Conditions d’utilisation')}</Link></li>
            <li><Link to={localPath('/mentions-legales')}>{t('Mentions légales')}</Link></li>
          </ul>
        </div>
        <div>
          <h2>{t('Confidentialité par réseau')}</h2>
          <ul className="lp-foot-cols">
            {PLATFORM_LEGAL.map(p => <li key={p.slug}><Link to={localPath(legalPath(p.slug))}>{p.label}</Link></li>)}
          </ul>
        </div>
      </div>
    </footer>
  )
}
