import { useState, type CSSProperties } from 'react'
import { PLATFORM_LABEL } from '../../api'
import { PlatformLogo } from '../../components/PlatformLogo'
import { PLATEFORMES, type Reseau } from '../../core/fonctionnalites.ts'
import { t } from '../../i18n'

const HEURE = '18:00'
/** Couches intermédiaires du boîtier, entre l'écran et le dos : elles remplissent les coins arrondis que les tranches
 *  droites (inset du rayon) laissent vides. */
const COUCHES = [-0.25, 0, 0.25]

/** Avance à donner à l'entrée animée. Le HTML pré-rendu la démarre au premier affichage, puis React remplace ce HTML
 *  au montage : sans avance, le téléphone et ses notifications repartiraient de zéro. Pré-rendu : aucune avance. */
function avanceAnimation(): number {
  if (typeof window === 'undefined') return 0
  const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0
  return Math.max(0, Math.round(performance.now() - fcp))
}

function Telephone() {
  const corvees: Record<Reseau, string> = {
    tiktok: t('Vidéo à réimporter'),
    youtube: t('Titre et miniature à refaire'),
    instagram: t('Légende à recopier'),
    threads: t('Texte à recoller'),
    facebook: t('Reel à republier'),
  }
  return (
    <div className="ta-scene" aria-hidden="true">
      <div className="ta-ombre" />
      <div className="ta-tel">
        <div className="ta-tel-dos" />
        {COUCHES.map(z => <div key={z} className="ta-tel-couche" style={{ '--z': z } as CSSProperties} />)}
        <div className="ta-tel-tranche ta-tel-droite" />
        <div className="ta-tel-tranche ta-tel-gauche" />
        <div className="ta-tel-tranche ta-tel-haut" />
        <div className="ta-tel-tranche ta-tel-bas" />
        <div className="ta-tel-avant">
          <div className="ta-ecran">
            <span className="ta-ilot" />
            <span className="ta-heure">{HEURE}</span>
          </div>
        </div>
      </div>
      <ul className="ta-notifs">
        {PLATEFORMES.map((p, i) => (
          <li key={p} className="ta-notif" style={{ '--i': i } as CSSProperties}>
            <PlatformLogo platform={p} size={22} />
            <span className="ta-notif-txt">
              <span className="ta-notif-h"><b>{PLATFORM_LABEL[p]}</b><small>{t('maintenant')}</small></span>
              <span>{corvees[p]}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function Probleme() {
  const [avance] = useState(avanceAnimation)
  const n = PLATEFORMES.length
  return (
    <section className="ta-sec ta-pb" aria-labelledby="ta-pb-titre" style={{ '--ta-avance': `${-avance}ms` } as CSSProperties}>
      <div className="ta-wrap ta-pb-in">
        <div className="ta-pb-texte">
          <h1 id="ta-pb-titre">{t('tu postes encore à la main sur {n} réseaux ?', { n })}</h1>
          <p className="ta-pb-lead">{t('Une vidéo, {n} applis à ouvrir, la même légende recopiée {n} fois.', { n })}</p>
        </div>
        <Telephone />
      </div>
    </section>
  )
}
