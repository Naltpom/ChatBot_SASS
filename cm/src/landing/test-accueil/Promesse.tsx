import { useState, type CSSProperties } from 'react'
import { PLATFORM_LABEL } from '../../api'
import { PlatformLogo } from '../../components/PlatformLogo'
import type { Reseau } from '../../core/fonctionnalites.ts'
import { t } from '../../i18n'

const ORDRE = ['instagram', 'tiktok', 'youtube', 'threads', 'facebook'] as const satisfies readonly Reseau[]

function Coche() {
  return (
    <svg className="ta-pm-coche" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
      <circle cx="10" cy="10" r="10" />
      <path d="M5.6 10.3l3 3 5.8-6.2" pathLength={1} />
    </svg>
  )
}

function Video() {
  return (
    <div className="ta-pm-video" aria-hidden="true">
      <span className="ta-pm-video-h">{t('Nouvelle publication')}</span>
      <span className="ta-pm-vignette" />
      <span className="ta-pm-cibles">
        {ORDRE.map(p => <PlatformLogo key={p} platform={p} size={16} />)}
      </span>
    </div>
  )
}

export default function Promesse() {
  // Compteur d'envois : la scène remonte à chaque clic, et l'envoi se rejoue depuis la carte vidéo.
  const [envois, setEnvois] = useState(0)
  const fait = envois > 0
  return (
    <section className={fait ? 'ta-sec ta-pm ta-pm-fait' : 'ta-sec ta-pm'} aria-labelledby="ta-pm-titre">
      <div className="ta-wrap ta-pm-in">
        <div className="ta-pm-texte">
          <h2 id="ta-pm-titre">
            <span>{t('Planifiez une fois.')}</span> <span className="ta-pm-em">{t('Publiez partout.')}</span>
          </h2>
          <button type="button" className="ta-pm-bouton" onClick={() => setEnvois(n => n + 1)}>{t('Publier partout')}</button>
          <p className="sr-only" role="status">{fait ? t('Publié sur {n} comptes, à l’heure.', { n: ORDRE.length }) : ''}</p>
        </div>
        <div key={envois} className="ta-pm-scene">
          <Video />
          <ul className="ta-pm-cartes">
            {ORDRE.map((p, i) => (
              <li key={p} className="ta-pm-carte" style={{ '--i': i } as CSSProperties}>
                <span className="ta-pm-vignette" aria-hidden="true" />
                <span className="ta-pm-reseau"><PlatformLogo platform={p} size={20} /><b>{PLATFORM_LABEL[p]}</b></span>
                <span className="ta-pm-statut"><Coche />{t('Publié')}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  )
}
