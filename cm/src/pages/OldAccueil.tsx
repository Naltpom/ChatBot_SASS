// Accueil gardé à /old-accueil, hors des moteurs de recherche. Une seule action principale (créer un compte), une
// preuve à côté (captures réelles de l'app, données de démonstration), les objections dans la FAQ. Rien d'inventé : pas
// d'avis, pas de logo client, pas de chiffre, et chaque réseau montré dans la vue d'une personne de la bêta
// (plateformes-logic). Seule la première capture est chargée sans attendre le défilement.
import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from '../components/ui'
import { PlatformLogo } from '../components/PlatformLogo'
import { useSession } from '../session'
import '../landing.css'
import imgNouvelle from '../landing/nouvelle.webp'
import imgPlanning from '../landing/planning.webp'
import imgCommentaires from '../landing/commentaires.webp'
import imgStats from '../landing/stats.webp'
import imgApps from '../landing/apps.webp'
import Demo from '../landing/Demo'
import AppsFamille from '../landing/AppsFamille'
import PiedDePage from '../landing/PiedDePage'
import Reseaux from '../landing/Reseaux'
import { FAQ } from '../landing/faq'
import { landingSteps } from '../landing/etapes-logic'
import { betaNetworkStates, isOpen } from '../landing/plateformes-logic'
import { getLang, t } from '../i18n'
import '../launch.css'

const CTA = 'Planifier mes vidéos gratuitement'
// Bêta privée (CM_APP_AVAILABLE=false, lu à l'ouverture de la page) : l'inscription réserve une place sur la liste.
const CTA_BETA = 'Rejoindre la bêta privée'
// « Donner mon avis » : le formulaire de l'app (connexion ou inscription d'abord) : on sait qui écrit.
const FEEDBACK = '/avis'
// Lien du Play Store : à renseigner quand l'app sera publique. Vide = badge masqué.
const PLAY_STORE_URL = ''

const NETWORKS = betaNetworkStates()
const OPEN = NETWORKS.filter(isOpen)
const SOON = NETWORKS.filter(n => !isOpen(n))

function Check() {
  return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>
}

/** Capture d'écran de l'app dans un cadre de téléphone. */
function Phone({ src, alt, eager = false }: { src: string; alt: string; eager?: boolean }) {
  return (
    <div className="lp-phone">
      <img src={src} alt={alt} width={540} height={978} loading={eager ? 'eager' : 'lazy'} decoding="async" />
    </div>
  )
}

const FEATURES: { k: string; title: string; text: string; img: string; alt: string }[] = [
  { k: 'Nouvelle publication', title: 'Un contenu, tous tes comptes.', img: imgNouvelle,
    text: 'Choisis le type de publication, envoie le fichier une fois, puis les comptes, une légende commune ou propre à chacun, et l’heure. Un type qu’aucun de tes comptes ne reçoit est grisé.',
    alt: 'Écran Nouvelle publication : la grille des types de publication, « Vidéo » choisie' },
  { k: 'Planning', title: 'Toute ta semaine d’un coup d’œil.', img: imgPlanning,
    text: 'Ce qui est programmé, ce qui est parti et ce qui a échoué, jour par jour. Chaque publication montre son statut sur chaque réseau.',
    alt: 'Le planning : la semaine, et les publications du jour sur TikTok, YouTube, LinkedIn et en podcast' },
  { k: 'Commentaires', title: 'Tes commentaires dans une seule boîte.', img: imgCommentaires,
    text: 'Avec Community Manager, les commentaires de tes comptes arrivent au même endroit : tu les lis, tu les ranges par étiquettes et tu ouvres la publication d’un geste. Aujourd’hui pour YouTube, en lecture ; la réponse attend la revue de Google.',
    alt: 'Écran Commentaires : commentaires YouTube avec leurs étiquettes' },
  { k: 'Statistiques', title: 'Tes chiffres réunis, sans tableur.', img: imgStats,
    text: 'Vues, abonnés, engagement et publications sur 7 jours, 30 jours, 90 jours ou un an, par compte ou par groupe. Aujourd’hui pour YouTube ; les autres réseaux suivent leurs validations.',
    alt: 'Écran Statistiques : vues, abonnés, engagement et publications sur 30 jours' },
]

const FOUNDER = [
  'J’ai créé un compte Instagram, puis un second. Publier régulièrement demandait une planification, et l’app ne le permettait pas. Ensuite, pour plus de visibilité, pourquoi ne pas publier sur TikTok et YouTube ? Là, une vraie galère : je me retrouve avec 6 comptes, un planning pour chacun, et les mêmes vidéos en plus.',
  'J’ai cherché à automatiser, mais je ne gardais aucun visuel, ni la cohérence, ni même le suivi des stats. Certes, avec l’IA, on peut demander des bilans, mais rien n’est moins sûr. Donc l’appli, c’était pour moi.',
  'Puis, au fil des démarches de demande d’API auprès de TikTok, Meta et YouTube, il fallait qu’elle ne soit pas personnelle mais utilisable par tous. La voici en bêta : elle publie sur YouTube, Instagram, Threads, Facebook, LinkedIn et ton podcast, et sur TikTok, où tu valides la publication. Pour moi, c’était simple : un dev s’y retrouve avec 10 000 fonctionnalités partout. Mais pour des personnes qui veulent juste partager leur contenu sur leurs réseaux, je cherche la simplicité, l’efficacité et le coût le moins cher pour toi.',
  'Les axes d’amélioration sont immenses dans ma tête, et pas encore cadrés. Pour l’instant, recueillir tes avis et tes façons de faire est la plus grande valeur ajoutée de l’app. On le sait, les serveurs, les outils, le développement, ce n’est pas gratuit : pour l’instant, tes retours sont la vraie monnaie. Et si un jour un système d’abonnement est mis en place, les bêta-testeurs garderont une certaine liberté.',
]

const names = (list: readonly { name: string }[]) => {
  const n = list.map(x => x.name)
  return n.length > 1 ? t('{first} et {last}', { first: n.slice(0, -1).join(', '), last: n.at(-1) }) : n[0]
}

export default function OldAccueil() {
  const { appUrl, launchStatus } = useSession()
  const beta = launchStatus ? !launchStatus.available : false
  const cta = beta ? CTA_BETA : CTA
  const steps = landingSteps(beta)
  useEffect(() => { document.title = t('Chapote CM · Planifie une fois, publie partout sur tes réseaux sociaux') }, [])
  // Hors des moteurs de recherche, comme dans son HTML pré-rendu ; ses liens ne sont pas suivis par ceux qui exécutent
  // le script.
  useEffect(() => {
    const m = document.createElement('meta'); m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.append(m)
    return () => { m.remove() }
  }, [])
  // Apparition au défilement : un seul observateur pour toute la page. Sans lui, tout reste visible.
  const page = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = page.current
    if (!el || !('IntersectionObserver' in window) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    el.classList.add('lp-js')
    const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) } }),
      { rootMargin: '0px 0px -10% 0px' })
    el.querySelectorAll('.lp-rv').forEach(x => io.observe(x))
    return () => io.disconnect()
  }, [])

  return (
    <div className="lp" ref={page}>
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to="/" className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav" aria-label={t('Sections')}>
            <a href="#reseaux">{t('Réseaux')}</a><a href="#produit">{t('Fonctionnalités')}</a><a href="#apps">{t('Apps')}</a>
            <a href="#etapes">{t('Comment ça marche')}</a><a href="#faq">{t('Questions')}</a>
          </nav>
          <Link to="/connexion" className="lp-login">{t('Se connecter')}</Link>
        </div>
      </header>

      <main id="contenu">
        <section className="lp-hero" aria-labelledby="lp-titre">
          <div className="lp-wrap lp-hero-in">
            <div>
              {beta && <p className="lp-beta"><i aria-hidden="true" />{launchStatus?.waitlist_count
                ? t('Bêta privée · {n} personnes déjà sur la liste', { n: launchStatus.waitlist_count.toLocaleString(getLang() === 'en' ? 'en-GB' : 'fr-FR') })
                : t('Bêta privée · ouverture par petits groupes')}</p>}
              <ul className="lp-plats" aria-label={t('Réseaux pris en charge')}>
                {OPEN.map(n => <li key={n.platform}><PlatformLogo platform={n.platform} size={14} />{n.name}</li>)}
                {SOON.length > 0 && (
                  <li className="lp-soon">
                    <a href="#reseaux" aria-label={t('Bientôt : {names}', { names: names(SOON) })}>
                      {SOON.map(n => <PlatformLogo key={n.platform} platform={n.platform} size={14} />)}{t('bientôt')}
                    </a>
                  </li>
                )}
              </ul>
              <h1 id="lp-titre">{t('Planifie une fois.')} <em>{t('Publie partout.')}</em></h1>
              <p className="lp-lead">{t('Tes vidéos, images, textes et épisodes de podcast partent à l’heure choisie, sur tous tes comptes. Statistiques et commentaires au même endroit.')}</p>
              <div className="lp-act">
                <Link to="/inscription" className="lp-cta">{t(cta)}<span aria-hidden="true" className="lp-arrow">→</span></Link>
                <ul className="lp-proof">
                  <li><Check />{t('Connexion officielle à chaque réseau, sans tes mots de passe')}</li>
                  <li><Check />{t('Tes fichiers hébergés en France')}</li>
                </ul>
              </div>
            </div>
            <figure className="lp-shot lp-hero-shot">
              <div className="lp-phone"><Demo /></div>
              <figcaption>{t('Essaie : c’est l’écran de l’app, avec une vidéo de démonstration. Rien n’est publié.')}</figcaption>
            </figure>
          </div>
        </section>

        <Reseaux networks={NETWORKS} />

        <section id="produit" className="lp-sec lp-alt" aria-labelledby="lp-produit">
          <div className="lp-wrap">
            <h2 id="lp-produit">{t('Ce que fait Chapote CM')}</h2>
            <p className="lp-sub">{t('Tout ce qu’il faut pour publier régulièrement, sans jongler entre les applications de chaque réseau.')}</p>
            {FEATURES.map((f, i) => (
              <div key={f.k} className={`lp-feat lp-rv${i % 2 ? ' rev' : ''}`}>
                <div className="lp-ft"><p className="lp-k">{t(f.k)}</p><h3>{t(f.title)}</h3><p>{t(f.text)}</p></div>
                <div className="lp-shot"><Phone src={f.img} alt={t(f.alt)} eager={i === 0} /></div>
              </div>
            ))}
            <div className="lp-more lp-rv">
              <p className="lp-k">{t('Groupes et partage')}</p>
              <h3>{t('Par client, artiste ou chaîne. Et en équipe.')}</h3>
              <p>{t('Range tes comptes en groupes : la puce « Afficher » réduit le planning, les statistiques et les commentaires à un groupe. Partage un groupe avec d’autres personnes, avec le rôle Admin, Peut publier ou Lecture seule.')}</p>
            </div>
          </div>
        </section>

        <AppsFamille shot={<Phone src={imgApps} alt={t('Menu « Tes apps » : Content Manager, Community Manager, Clip Maker et Chain Maker')} />} />

        <section id="etapes" className="lp-sec lp-alt" aria-labelledby="lp-etapes">
          <div className="lp-wrap">
            <h2 id="lp-etapes">{t('Comment ça marche')}</h2>
            <p className="lp-sub">{beta
              ? t('Pendant la bêta privée, les places s’ouvrent par petits groupes. Ensuite, Chapote CM te guide jusqu’à ta première vidéo.')
              : t('Une fois ton compte créé, Chapote CM te guide jusqu’à ta première vidéo.')}</p>
            <ol className="lp-steps lp-rv">
              {steps.map((s, i) => <li key={s.title}><b aria-hidden="true">{i + 1}</b><h3>{t(s.title)}</h3><p>{t(s.text)}</p></li>)}
            </ol>
          </div>
        </section>

        <section className="lp-sec" aria-labelledby="lp-pourquoi">
          <div className="lp-wrap">
            <figure className="lp-founder lp-rv">
              <h2 id="lp-pourquoi">{t('Pourquoi Chapote CM')}</h2>
              <blockquote>{FOUNDER.map(p => <p key={p}>{t(p)}</p>)}</blockquote>
              <figcaption><BrandMark size={36} /><span><b>Nathan</b><small>{t('Créateur de Chapote')}</small></span></figcaption>
              <Link className="lp-link lp-fb" to={FEEDBACK}>{t('Donner mon avis à Nathan')}</Link>
            </figure>
          </div>
        </section>

        <section id="faq" className="lp-sec lp-alt" aria-labelledby="lp-faq">
          <div className="lp-wrap">
            <h2 id="lp-faq">{t('Questions fréquentes')}</h2>
            <div className="lp-faq">
              {FAQ.map(([q, a], i) => <details key={q} open={i === 0}><summary>{t(q)}</summary><p>{t(a)}</p></details>)}
            </div>
          </div>
        </section>

        <section className="lp-sec" aria-labelledby="lp-fin">
          <div className="lp-wrap">
            <div className="lp-final lp-rv">
              <h2 id="lp-fin">{t('Ta prochaine publication part à l’heure, sur tous tes comptes.')}</h2>
              <div className="lp-act center">
                <Link to="/inscription" className="lp-cta">{t(cta)}<span aria-hidden="true" className="lp-arrow">→</span></Link>
                <Link to="/connexion" className="lp-link">{t('J’ai déjà un compte')}</Link>
              </div>
              {PLAY_STORE_URL && <a className="lp-store" href={PLAY_STORE_URL} rel="noopener">{t('Disponible sur Google Play')}</a>}
            </div>
          </div>
        </section>
      </main>

      <PiedDePage chapote={appUrl.replace(/\/$/, '')} feedback={FEEDBACK} />
    </div>
  )
}
