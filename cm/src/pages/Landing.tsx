// Page d'accueil publique de cm.chapote.fr (v4), vue sans être connecté. Une seule action principale
// (créer un compte), une preuve à côté (captures réelles de l'app, données de démonstration), les
// objections dans la FAQ. Rien d'inventé : pas d'avis, pas de logo client, pas de chiffre.
// Pas de librairie d'animation ; seule la capture du haut est chargée tout de suite.
import { useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { BrandMark } from '../components/ui'
import { useSession } from '../session'
import '../landing.css'
import imgPlanning from '../landing/planning.webp'
import imgNouvelle from '../landing/nouvelle.webp'
import imgStats from '../landing/stats.webp'
import imgGroupes from '../landing/groupes.webp'
import Demo from '../landing/Demo'
import { getLang, t } from '../i18n'
import { POST_KINDS_PAGE } from '../core/post-kinds-page.ts'
import '../launch.css'

const CTA = 'Planifier mes vidéos gratuitement'
// Bêta privée (CM_APP_AVAILABLE=false, lu à l'ouverture de la page) : l'inscription réserve une place sur la liste.
const CTA_BETA = 'Rejoindre la bêta privée'
// « Donner mon avis » : le formulaire de l'app (connexion ou inscription d'abord) : on sait qui écrit.
const FEEDBACK = '/avis'
// Lien du Play Store : à renseigner quand l'app sera publique. Vide = badge masqué.
const PLAY_STORE_URL = ''

function Check() {
  return <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 10.5l4 4 8-9" /></svg>
}

/** Capture d'écran de l'app dans un cadre de téléphone. */
function Phone({ src, alt }: { src: string; alt: string }) {
  return (
    <div className="lp-phone">
      <img src={src} alt={alt} width={540} height={978} loading="lazy" decoding="async" />
    </div>
  )
}

const FEATURES: { k: string; title: string; text: string; img: string; alt: string }[] = [
  { k: 'Publication multi-réseaux', title: 'Une vidéo, tous vos comptes.', img: imgNouvelle,
    text: 'Envoyez la vidéo une fois. Choisissez les comptes TikTok, YouTube et Instagram, une légende commune ou propre à chacun, et l’heure. Rien ne part avant.',
    alt: 'Écran Nouvelle publication : choix de la vidéo, titre, légende et comptes' },
  { k: 'Planning', title: 'Toute la semaine d’un coup d’œil.', img: imgPlanning,
    text: 'Ce qui est programmé, ce qui est parti et ce qui a échoué, jour par jour. Chaque publication montre son statut sur chaque réseau.',
    alt: 'Le planning : la semaine, et les publications du jour programmées sur TikTok, YouTube et Instagram' },
  { k: 'Statistiques', title: 'Vos chiffres réunis, sans tableur.', img: imgStats,
    text: 'Vues, abonnés, j’aime, partages et engagement sur 7 jours, 30 jours, 90 jours ou un an. Par compte ou par groupe.',
    alt: 'Écran Statistiques : vues, abonnés, engagement et vidéos publiées sur 30 jours' },
  { k: 'Groupes et partage', title: 'Par client, artiste ou chaîne. Et en équipe.', img: imgGroupes,
    text: 'Rangez vos comptes en groupes : planning et statistiques se filtrent d’un geste. Partagez un groupe avec d’autres personnes, comme administrateur, éditeur ou lecteur.',
    alt: 'Écran Groupes : création d’un groupe et choix de ses comptes' },
]

// Aussi publiée en données structurées FAQPage sur l'accueil (scripts/prerender.mjs) : texte affiché = texte déclaré.
export const FAQ: [string, string][] = [
  ['Chapote CM, c’est quoi ?', 'Un planificateur de réseaux sociaux gratuit, pensé pour les community managers, content managers, créateurs et agences : vous programmez vos vidéos courtes sur TikTok, YouTube Shorts et Instagram Reels, sur tous vos comptes en une fois, puis vous suivez vos statistiques au même endroit.'],
  ['Mes comptes sont-ils en sécurité ?', 'Vous vous connectez par les pages officielles de TikTok, de Google (YouTube) et de Meta (Instagram). Chapote CM ne voit jamais vos mots de passe. Vous pouvez retirer l’accès à tout moment, depuis Chapote CM ou depuis le réseau.'],
  ['Où vont mes vidéos ?', 'Chez Chapote, dans un espace de stockage privé hébergé en France (OVHcloud). Elles partent sur vos réseaux à l’heure prévue, puis restent dans la limite du quota de votre espace : quand il est plein, Chapote vous demande votre accord avant de retirer le média des plus anciennes déjà publiées, jamais celui d’une vidéo programmée. Vous pouvez aussi choisir de supprimer vos médias publiés 7, 30 ou 90 jours après leur publication.'],
  ['Combien ça coûte ?', 'Chapote CM est gratuit pendant la bêta. Si un abonnement arrive un jour, les bêta-testeurs garderont une certaine liberté.'],
  ['Puis-je travailler en équipe ?', 'Oui. Partagez un groupe de comptes avec d’autres personnes. Chacun voit le planning et les statistiques de ce groupe, selon son rôle : administrateur, éditeur ou lecteur.'],
  ['Quels réseaux sont pris en charge ?', 'TikTok, YouTube Shorts et Instagram Reels (compte professionnel Créateur ou Entreprise). Plusieurs comptes par réseau.'],
  ['Faut-il un nouveau compte ?', 'Non si vous en avez déjà un : c’est le même compte Chapote que sur chapote.fr, par e-mail ou avec Google.'],
]

export default function Landing() {
  const { appUrl, launchStatus } = useSession()
  const beta = launchStatus ? !launchStatus.available : false
  const cta = beta ? CTA_BETA : CTA
  useEffect(() => { document.title = t('Chapote CM · Planifier ses vidéos TikTok, YouTube Shorts et Instagram Reels (gratuit)') }, [])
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
  const chapote = appUrl.replace(/\/$/, '')

  return (
    <div className="lp" ref={page}>
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <header className="lp-top">
        <div className="lp-wrap lp-top-row">
          <Link to="/" className="lp-brand" aria-label={t('Chapote CM, accueil')}><BrandMark size={32} /><span>Chapote CM</span></Link>
          <nav className="lp-nav" aria-label={t('Sections')}>
            <a href="#produit">{t('Fonctionnalités')}</a><a href="#etapes">{t('Comment ça marche')}</a><a href="#faq">{t('Questions')}</a>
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
                <li><i className="lp-dot tt" />TikTok</li><li><i className="lp-dot yt" />YouTube</li><li><i className="lp-dot ig" />Instagram</li>
              </ul>
              <h1 id="lp-titre">{t('Planifiez une fois.')} <em>{t('Publiez partout.')}</em></h1>
              <p className="lp-lead">{t('Vos vidéos courtes sur TikTok, YouTube et Instagram, à l’heure choisie, sur tous vos comptes. Et toutes vos statistiques au même endroit.')}</p>
              <div className="lp-act">
                <Link to="/inscription" className="lp-cta">{t(cta)}<span aria-hidden="true" className="lp-arrow">→</span></Link>
                <ul className="lp-proof">
                  <li><Check />{beta ? t('Testeurs Android en avant-première') : t('Gratuit pendant la bêta')}</li>
                  <li><Check />{t('Connexion officielle TikTok, Google et Meta')}</li>
                  <li><Check />{t('Vos vidéos stockées en France')}</li>
                </ul>
              </div>
            </div>
            <figure className="lp-shot lp-hero-shot">
              <div className="lp-phone"><Demo /></div>
              <figcaption>{t('Essayez : c’est l’écran de l’app, avec une vidéo de démonstration. Rien n’est publié.')}</figcaption>
            </figure>
          </div>
        </section>

        <section id="produit" className="lp-sec lp-alt" aria-labelledby="lp-produit">
          <div className="lp-wrap">
            <h2 id="lp-produit">{t('Ce que fait Chapote CM')}</h2>
            <p className="lp-sub">{t('Tout ce qu’il faut pour publier régulièrement, sans jongler entre trois applications.')}</p>
            {FEATURES.map((f, i) => (
              <div key={f.k} className={`lp-feat lp-rv${i % 2 ? ' rev' : ''}`}>
                <div className="lp-ft"><p className="lp-k">{t(f.k)}</p><h3>{t(f.title)}</h3><p>{t(f.text)}</p></div>
                <div className="lp-shot"><Phone src={f.img} alt={t(f.alt)} /></div>
              </div>
            ))}
          </div>
        </section>

        <section id="etapes" className="lp-sec" aria-labelledby="lp-etapes">
          <div className="lp-wrap">
            <h2 id="lp-etapes">{t('Prêt en trois étapes')}</h2>
            <ol className="lp-steps lp-rv">
              <li><b aria-hidden="true">1</b><h3>{t('Connectez vos comptes')}</h3><p>{t('Par les connexions officielles de TikTok, Google et Meta.')}</p></li>
              <li><b aria-hidden="true">2</b><h3>{t('Planifiez')}</h3><p>{t('Une vidéo, les comptes ou un groupe, et l’heure.')}</p></li>
              <li><b aria-hidden="true">3</b><h3>{t('Suivez les résultats')}</h3><p>{t('Le statut de chaque publication, puis vos statistiques.')}</p></li>
            </ol>
          </div>
        </section>

        <section className="lp-sec lp-why" aria-labelledby="lp-pourquoi">
          <div className="lp-wrap">
            <figure className="lp-founder lp-rv">
              <h2 id="lp-pourquoi">{t('Pourquoi Chapote CM')}</h2>
              <blockquote>
                <p>{t('J’ai créé un compte Instagram, puis un second. Publier régulièrement demandait une planification, et l’app ne le permettait pas. Ensuite, pour plus de visibilité, pourquoi ne pas publier sur TikTok et YouTube ? Là, une vraie galère : je me retrouve avec 6 comptes, un planning pour chacun, et les mêmes vidéos en plus.')}</p>
                <p>{t('J’ai cherché à automatiser, mais je ne gardais aucun visuel, ni la cohérence, ni même le suivi des stats. Certes, avec l’IA, on peut demander des bilans, mais rien n’est moins sûr. Donc l’appli, c’était pour moi.')}</p>
                <p>{t('Puis, au fil des démarches de demande d’API auprès de TikTok, Meta et YouTube, il fallait qu’elle ne soit pas personnelle mais utilisable par tous. La voici en V1, pour publier des vidéos courtes verticales sur TikTok, Instagram et YouTube. Pour moi, c’était simple : un dev s’y retrouve avec 10 000 fonctionnalités partout. Mais pour des personnes qui veulent juste partager leur contenu sur leurs réseaux, je cherche la simplicité, l’efficacité et le coût le moins cher pour vous.')}</p>
                <p>{t('Les axes d’amélioration sont immenses dans ma tête, et pas encore cadrés. Pour l’instant, recueillir vos avis et vos façons de faire est la plus grande valeur ajoutée de l’app. On le sait, les serveurs, les outils, le développement, ce n’est pas gratuit : pour l’instant, vos retours sont la vraie monnaie. Et si un jour un système d’abonnement est mis en place, les bêta-testeurs garderont une certaine liberté.')}</p>
              </blockquote>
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
              <h2 id="lp-fin">{t('Votre prochaine vidéo part à l’heure, partout.')}</h2>
              <div className="lp-act center">
                <Link to="/inscription" className="lp-cta">{t(cta)}<span aria-hidden="true" className="lp-arrow">→</span></Link>
                <Link to="/connexion" className="lp-link">{t('J’ai déjà un compte')}</Link>
              </div>
              {PLAY_STORE_URL && <a className="lp-store" href={PLAY_STORE_URL} rel="noopener">{t('Disponible sur Google Play')}</a>}
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-foot">
        <div className="lp-wrap lp-foot-in">
          <div><p className="lp-foot-brand"><BrandMark size={24} />Chapote CM</p><p>{t('Planification et statistiques pour TikTok, YouTube et Instagram.')}</p></div>
          <div><h2>Chapote</h2><ul><li><a href={chapote}>chapote.fr</a></li><li><Link to="/fonctionnalites">{t('Fonctionnalités par réseau')}</Link></li><li><Link to="/vision">{t('Les réseaux qui arrivent')}</Link></li><li><Link to="/connecteur-mcp">{t('Connecteur MCP pour assistants IA')}</Link></li><li><Link to={POST_KINDS_PAGE}>{t('Types de publication et règles par réseau')}</Link></li><li><Link to="/connexion">{t('Se connecter')}</Link></li><li><Link to={FEEDBACK}>{t('Donner mon avis')}</Link></li></ul></div>
          <div><h2>{t('Légal')}</h2><ul><li><Link to="/privacy">{t('Confidentialité')}</Link></li><li><Link to="/terms">{t('Conditions d’utilisation')}</Link></li><li><Link to="/mentions-legales">{t('Mentions légales')}</Link></li></ul></div>
          <div><h2>{t('Plateformes')}</h2><ul><li><a href={`${chapote}/legal/tiktok-confidentialite`}>TikTok</a></li><li><a href={`${chapote}/legal/youtube-confidentialite`}>YouTube</a></li><li><a href={`${chapote}/legal/instagram-confidentialite`}>Instagram</a></li></ul></div>
        </div>
      </footer>
    </div>
  )
}
