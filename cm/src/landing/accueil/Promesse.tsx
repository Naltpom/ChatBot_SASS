import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { PlatformLogo } from '../../components/PlatformLogo'
import { t } from '../../i18n'
import { localPath } from '../../public-links'
import { demoNets, doneText, statusText, type DemoNet } from '../demo-logic.ts'
import { betaNetworkStates } from '../plateformes-logic.ts'
import { repartition } from './accueil-logic.ts'
import './promesse.css'

const ETATS = betaNetworkStates()
const R = repartition(demoNets(ETATS))
/** Ceux qui reçoivent la vidéo d'abord, puis ceux qui arrivent. */
const NETS = [...R.direct, ...R.brouillon, ...R.bientot]
const OUVERTS = [...R.direct, ...R.brouillon]
/** Précision de l'état du réseau (flux RSS, limite), ou null. */
const DETAIL = Object.fromEntries(ETATS.map(s => [s.platform, s.detail]))

function Coche() {
  return (
    <svg className="tr-pm-coche" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <circle cx="10" cy="10" r="10" />
      <path d="M5.6 10.3l3 3 5.8-6.2" pathLength={1} />
    </svg>
  )
}

/** Envoyée en brouillon : flèche vers la boîte de l'app du réseau. */
function Boite() {
  return (
    <svg className="tr-pm-coche tr-pm-boite" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <circle cx="10" cy="10" r="10" />
      <path d="M10 5v6.4M7.2 8.8 10 11.6l2.8-2.8M6 14.6h8" pathLength={1} />
    </svg>
  )
}

function Statut({ n }: { n: DemoNet }) {
  if (n.off) return <span className="tr-pm-statut">{t(n.badge ?? '')}</span>
  const s = statusText(n.done, n.name)
  return <span className="tr-pm-statut">{n.done === 'inbox' ? <Boite /> : <Coche />}{t(s.text, s.vars)}</span>
}

function Video() {
  return (
    <div className="tr-pm-video" aria-hidden="true">
      <span className="tr-pm-video-h">{t('Nouvelle publication')}</span>
      <span className="tr-pm-vignette" />
      <span className="tr-pm-cibles">
        {OUVERTS.map(n => <PlatformLogo key={n.platform} platform={n.platform} size={16} />)}
      </span>
    </div>
  )
}

/** Sans script (pré-rendu) ou en mouvement réduit, les cartes sont posées dans leur état final. Sinon la carte vidéo
 *  attend que la scène arrive à l'écran, puis l'envoi se joue seul ; le bouton le rejoue. */
function useEnvoi() {
  const section = useRef<HTMLElement>(null)
  const [envois, setEnvois] = useState(0)
  useEffect(() => {
    const el = section.current
    if (!el || typeof IntersectionObserver === 'undefined' || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    el.dataset.etat = 'attente'
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return
      setEnvois(n => n || 1)
      io.disconnect()
    }, { rootMargin: '0px 0px -35% 0px' })
    io.observe(el.querySelector('.tr-pm-scene') ?? el)
    return () => io.disconnect()
  }, [])
  return { section, envois, rejoue: () => setEnvois(n => n + 1) }
}

export default function Promesse() {
  const { section, envois, rejoue } = useEnvoi()
  const fin = doneText(OUVERTS.map(n => n.done))
  return (
    <section ref={section} id="reseaux" className={envois > 0 ? 'tr-sec tr-pm tr-pm-fait' : 'tr-sec tr-pm'} aria-labelledby="tr-pm-titre">
      <div className="tr-wrap tr-pm-in">
        <div className="tr-pm-texte">
          <h2 id="tr-pm-titre">{t('Planifie une fois.')}</h2>
          <p className="tr-sous">{t('Tu prépares la publication une fois pour tous tes comptes. Chaque carte montre ce que le réseau en fait aujourd’hui ; Instagram, Threads et Facebook sont en bêta Meta, pour les comptes testeurs.')}</p>
          <button type="button" className="tr-secondaire" onClick={rejoue}>{t('Rejouer la démo')}</button>
          <p className="sr-only" role="status">{envois > 0 ? t(fin.text, fin.vars) : ''}</p>
        </div>
        <div key={envois} className="tr-pm-jeu">
          <div className="tr-pm-scene">
            <Video />
            <ul className="tr-pm-cartes">
              {NETS.map((n, i) => (
                <li key={n.platform} className={n.off ? 'tr-pm-carte tr-pm-off' : 'tr-pm-carte'} style={{ '--i': i } as CSSProperties}>
                  <span className="tr-pm-vignette" aria-hidden="true" />
                  <span className="tr-pm-txt">
                    <span className="tr-pm-reseau"><PlatformLogo platform={n.platform} size={20} /><b>{n.name}</b></span>
                    <Statut n={n} />
                    {DETAIL[n.platform] && <small className="tr-pm-detail">{t(DETAIL[n.platform] ?? '')}</small>}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <p className="tr-pm-fin" aria-hidden="true">{t(fin.text, fin.vars)}</p>
        </div>
        <Link to={localPath('/fonctionnalites')} className="tr-lien">{t('Le détail, réseau par réseau')}&nbsp;→</Link>
      </div>
    </section>
  )
}
