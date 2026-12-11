// Accueil refait, en essai à côté de celui de « / » : une cible (publier la même vidéo sur plusieurs comptes), une
// promesse limitée aux réseaux qui publient vraiment, un bouton d'inscription à portée tout au long de la page.
// Rien d'inventé : pas d'avis, pas de chiffre d'utilisateurs, pas de prix futur.
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useSession } from '../session'
import { t } from '../i18n'
import '../landing.css'
import '../launch.css'
import '../landing/result/result.css'
import PiedDePage from '../landing/PiedDePage'
import { betaNetworkStates } from '../landing/plateformes-logic'
import { byReach, heroNetworks, pendingGroups, resultSteps } from '../landing/result/result-logic'
import { CTA, CTA_BETA, CTA_SHORT, CTA_SHORT_BETA, FAQ_RESULT, FEEDBACK } from '../landing/result/content'
import { finalTitle } from '../landing/result/text'
import CtaLink from '../landing/result/CtaLink'
import Features from '../landing/result/Features'
import Founder from '../landing/result/Founder'
import Hero from '../landing/result/Hero'
import Networks from '../landing/result/Networks'
import Problem from '../landing/result/Problem'
import Steps from '../landing/result/Steps'
import TopBar from '../landing/result/TopBar'

const NETWORKS = betaNetworkStates()
const SORTED = byReach(NETWORKS)
const HERO = heroNetworks(NETWORKS)
const PENDING = pendingGroups(NETWORKS)
const TITLE = 'Planificateur de vidéos gratuit en bêta · Chapote CM'

/** Vrai une fois le bouton du héros passé au-dessus de l'écran (pas tant qu'il est encore plus bas). */
function useHeroCtaGone(): boolean {
  const [gone, setGone] = useState(false)
  useEffect(() => {
    const el = document.querySelector('#lr-hero-cta')
    if (!el || !('IntersectionObserver' in window)) return
    const io = new IntersectionObserver(([e]) => setGone(!e.isIntersecting && e.boundingClientRect.top < 0))
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return gone
}

/** Apparition au défilement : un seul observateur pour toute la page. Sans lui, tout reste visible. */
function useReveal() {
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
  return page
}

export default function LandingResultPage() {
  const { appUrl, launchStatus } = useSession()
  const beta = launchStatus ? !launchStatus.available : false
  const cta = t(beta ? CTA_BETA : CTA)
  const ctaGone = useHeroCtaGone()
  const page = useReveal()
  // Même titre que le pré-rendu (scripts/prerender.mjs → META).
  useEffect(() => { document.title = t(TITLE) }, [])
  // Page d'essai : hors des moteurs de recherche, comme dans son HTML pré-rendu.
  useEffect(() => {
    const m = document.createElement('meta'); m.name = 'robots'; m.content = 'noindex,nofollow'
    document.head.append(m)
    return () => { m.remove() }
  }, [])

  return (
    <div className="lp lr" ref={page}>
      <a className="lp-skip" href="#contenu">{t('Aller au contenu')}</a>
      <TopBar cta={t(beta ? CTA_SHORT_BETA : CTA_SHORT)} ctaOn={ctaGone} />
      <main id="contenu">
        <Hero cta={cta} beta={beta} waitlist={launchStatus?.waitlist_count || null} hero={HERO} pending={PENDING} />
        <Problem />
        <Steps steps={resultSteps(beta)} beta={beta} cta={cta} />
        <Networks networks={SORTED} />
        <Features cta={cta} />
        <Founder cta={cta} />

        <section id="faq" className="lp-sec" aria-labelledby="lp-faq">
          <div className="lp-wrap">
            <h2 id="lp-faq">{t('Questions fréquentes')}</h2>
            <div className="lp-faq">
              {FAQ_RESULT.map(([q, a], i) => <details key={q} open={i === 0}><summary>{t(q)}</summary><p>{t(a)}</p></details>)}
            </div>
          </div>
        </section>

        <section className="lp-sec lr-end" aria-labelledby="lp-fin">
          <div className="lp-wrap">
            <div className="lp-final lp-rv">
              <h2 id="lp-fin">{finalTitle(HERO)}</h2>
              <p className="lr-final-sub">{t('Gratuit pendant la bêta. Tu retires l’accès d’un réseau quand tu veux.')}</p>
              <div className="lp-act center">
                <CtaLink label={cta} />
                <Link to="/connexion" className="lp-link">{t('J’ai déjà un compte')}</Link>
              </div>
            </div>
          </div>
        </section>
      </main>
      <PiedDePage chapote={appUrl.replace(/\/$/, '')} feedback={FEEDBACK} />
    </div>
  )
}
