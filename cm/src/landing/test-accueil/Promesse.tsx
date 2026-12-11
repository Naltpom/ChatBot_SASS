import { useState, type CSSProperties } from 'react'
import { PlatformLogo } from '../../components/PlatformLogo'
import { t } from '../../i18n'
import { demoNets, doneText, statusText, type DemoNet } from '../demo-logic.ts'
import { betaNetworkStates } from '../plateformes-logic.ts'
import './promesse.css'

const NETS = demoNets(betaNetworkStates())
const OUVERTS = NETS.filter(n => !n.off)

function Coche() {
  return (
    <svg className="ta-pm-coche" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <circle cx="10" cy="10" r="10" />
      <path d="M5.6 10.3l3 3 5.8-6.2" pathLength={1} />
    </svg>
  )
}

/** Envoyée en brouillon : flèche vers la boîte de l'app du réseau. */
function Boite() {
  return (
    <svg className="ta-pm-coche ta-pm-boite" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <circle cx="10" cy="10" r="10" />
      <path d="M10 5v6.4M7.2 8.8 10 11.6l2.8-2.8M6 14.6h8" pathLength={1} />
    </svg>
  )
}

function Statut({ n }: { n: DemoNet }) {
  if (n.off) return <span className="ta-pm-statut">{t(n.badge ?? '')}</span>
  const s = statusText(n.done, n.name)
  return <span className="ta-pm-statut">{n.done === 'inbox' ? <Boite /> : <Coche />}{t(s.text, s.vars)}</span>
}

function Video() {
  return (
    <div className="ta-pm-video" aria-hidden="true">
      <span className="ta-pm-video-h">{t('Nouvelle publication')}</span>
      <span className="ta-pm-vignette" />
      <span className="ta-pm-cibles">
        {OUVERTS.map(n => <PlatformLogo key={n.platform} platform={n.platform} size={16} />)}
      </span>
    </div>
  )
}

export default function Promesse() {
  // Compteur d'envois : la scène remonte à chaque clic, et l'envoi se rejoue depuis la carte vidéo.
  const [envois, setEnvois] = useState(0)
  const fait = envois > 0
  const fin = doneText(OUVERTS.map(n => n.done))
  return (
    <section className={fait ? 'ta-sec ta-pm ta-pm-fait' : 'ta-sec ta-pm'} aria-labelledby="ta-pm-titre">
      <div className="ta-wrap ta-pm-in">
        <div className="ta-pm-texte">
          <h2 id="ta-pm-titre">
            <span>{t('Planifie une fois.')}</span> <span className="ta-pm-em">{t('Publie partout.')}</span>
          </h2>
          <button type="button" className="ta-pm-bouton" onClick={() => setEnvois(n => n + 1)}>{t('Publier partout')}</button>
          <p className="sr-only" role="status">{fait ? t(fin.text, fin.vars) : ''}</p>
        </div>
        <div key={envois} className="ta-pm-scene">
          <Video />
          <ul className="ta-pm-cartes">
            {NETS.map((n, i) => (
              <li key={n.platform} className={n.off ? 'ta-pm-carte ta-pm-off' : 'ta-pm-carte'} style={{ '--i': i } as CSSProperties}>
                <span className="ta-pm-vignette" aria-hidden="true" />
                <span className="ta-pm-txt">
                  <span className="ta-pm-reseau"><PlatformLogo platform={n.platform} size={20} /><b>{n.name}</b></span>
                  <Statut n={n} />
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
