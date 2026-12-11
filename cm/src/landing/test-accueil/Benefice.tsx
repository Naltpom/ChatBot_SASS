import { useEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { PlatformLogo } from '../../components/PlatformLogo'
import { t } from '../../i18n'
import { betaNetworkStates } from '../plateformes-logic.ts'
import { autourDuNombre } from './benefice-logic.ts'
import './benefice.css'

const RESEAUX = betaNetworkStates()

function Chiffre({ n, gabarit, i, children }: { n: number; gabarit: string; i: number; children?: ReactNode }) {
  const [avant, apres] = autourDuNombre(gabarit)
  return (
    <li className="ta-bn-ligne" style={{ '--i': i } as CSSProperties}>
      <span className="ta-bn-texte">{avant}<span className="ta-bn-n">{n}</span><span className="ta-bn-mot">{apres}</span></span>
      {children}
    </li>
  )
}

export default function Benefice() {
  const liste = useRef<HTMLUListElement>(null)
  // Sans observateur ni JavaScript (pré-rendu), ou en mouvement réduit, les chiffres restent affichés.
  useEffect(() => {
    const el = liste.current
    if (!el || typeof IntersectionObserver === 'undefined' || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let premier = true
    const io = new IntersectionObserver(([e]) => {
      if (premier) {
        premier = false
        // Déjà à l'écran au montage : rien ne se cache ni ne se rejoue.
        if (e.isIntersecting || e.boundingClientRect.top < innerHeight) { io.disconnect(); return }
        el.dataset.etat = 'attente'
        return
      }
      if (!e.isIntersecting) return
      el.dataset.etat = 'vu'
      io.disconnect()
    }, { rootMargin: '0px 0px -20% 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return (
    <section className="ta-sec ta-bn" aria-labelledby="ta-bn-titre">
      <div className="ta-wrap">
        <ul ref={liste} className="ta-bn-chiffres">
          <Chiffre n={RESEAUX.length} gabarit={t('{n} plateformes')} i={0}>
            <div className="ta-bn-reseaux">
              <ul>
                {RESEAUX.map(s => (
                  <li key={s.platform} data-acces={s.access}>
                    <PlatformLogo platform={s.platform} size={22} />
                    <b>{s.name}</b>
                    <span className="ta-bn-etat">{t(s.badge)}</span>
                  </li>
                ))}
              </ul>
              <Link to="/fonctionnalites" className="ta-bn-lien">{t('Le détail, réseau par réseau')}&nbsp;→</Link>
            </div>
          </Chiffre>
          <Chiffre n={1} gabarit={t('{n} seul planning')} i={1} />
          <Chiffre n={0} gabarit={t('{n} copier-coller')} i={2} />
        </ul>
        <h2 id="ta-bn-titre" className="ta-bn-titre">
          <span>{t('Moins d’onglets.')}</span> <span className="ta-bn-em">{t('Plus de vidéos.')}</span>
        </h2>
      </div>
    </section>
  )
}
