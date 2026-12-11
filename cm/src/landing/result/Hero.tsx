// Héros : catégorie et offre dans le sourcil, promesse limitée aux réseaux qui publient vraiment, l'état des autres
// juste sous le bouton, et la démo qui se termine sur un lien vers l'inscription.
import { Link } from 'react-router-dom'
import { PlatformLogo } from '../../components/PlatformLogo'
import { getLang, t } from '../../i18n'
import Demo from '../Demo'
import type { HeroNetworks, PendingGroup } from './result-logic.ts'
import CtaLink from './CtaLink'
import { heroTarget, joinNames, lowerFirst } from './text'

function Check() {
  return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>
}

interface Props { cta: string; beta: boolean; waitlist: number | null; hero: HeroNetworks; pending: readonly PendingGroup[] }

export default function Hero({ cta, beta, waitlist, hero, pending }: Props) {
  return (
    <section className="lp-hero" aria-labelledby="lp-titre">
      <div className="lp-wrap lp-hero-in">
        <div>
          {beta && <p className="lp-beta"><i aria-hidden="true" />{waitlist
            ? t('Bêta privée · {n} personnes déjà sur la liste', { n: waitlist.toLocaleString(getLang() === 'en' ? 'en-GB' : 'fr-FR') })
            : t('Bêta privée · ouverture par petits groupes')}</p>}
          <p className="lr-eyebrow">{t('Planificateur de vidéos multi-comptes')}</p>
          <h1 id="lp-titre">{t('Planifie une fois.')} <em>{heroTarget(hero)}</em></h1>
          <p className="lp-lead">{t('Envoie le fichier une seule fois, choisis tes comptes et l’heure. Chapote CM publie, même ordinateur éteint.')}</p>
          <div className="lp-act">
            <CtaLink label={cta} id="lr-hero-cta" />
            <ul className="lp-proof">
              <li><Check />{t('Gratuit pendant la bêta')}</li>
              <li><Check />{t('Connexion officielle à chaque réseau, sans tes mots de passe')}</li>
              <li><Check />{t('Tes fichiers hébergés en France (OVHcloud)')}</li>
            </ul>
          </div>
          {pending.length > 0 && (
            <ul className="lr-pending" aria-label={t('Les autres réseaux')}>
              {pending.map(g => (
                <li key={g.networks[0].platform} data-reach={g.reach}>
                  <span className="lr-logos" aria-hidden="true">{g.networks.map(n => <PlatformLogo key={n.platform} platform={n.platform} size={16} />)}</span>
                  <span>{g.detail
                    ? t('{names} : {etat}, {raison}', { names: joinNames(g.networks.map(n => n.name)), etat: lowerFirst(t(g.badge)), raison: lowerFirst(t(g.detail)) })
                    : t('{names} : {etat}', { names: joinNames(g.networks.map(n => n.name)), etat: lowerFirst(t(g.badge)) })}</span>
                </li>
              ))}
              <li className="lr-pending-more"><a href="#reseaux">{t('Le point réseau par réseau')}</a></li>
            </ul>
          )}
        </div>
        <figure className="lp-shot lp-hero-shot">
          <div className="lp-phone"><Demo keepChoice /></div>
          <figcaption>{t('Essaie : c’est l’écran de l’app, avec une vidéo de démonstration. Rien n’est publié.')}</figcaption>
          <Link className="lp-link lr-demo-next" to="/inscription">{t('Fais-le avec tes vrais comptes')}<span aria-hidden="true" className="lp-arrow">→</span></Link>
        </figure>
      </div>
    </section>
  )
}
