import { useEffect, useLayoutEffect, useRef, type CSSProperties } from 'react'
import { PlatformLogo } from '../../components/PlatformLogo'
import type { Platform } from '../../core/platforms.ts'
import { locale, t } from '../../i18n'
import { betaNetworkStates } from '../plateformes-logic.ts'
import './probleme.css'

const HEURE = new Date(2026, 11, 10, 18, 0)
const RESEAUX = betaNetworkStates()
/** Couches intermédiaires du boîtier, entre l'écran et le dos : elles remplissent les coins arrondis que les tranches
 *  droites (inset du rayon) laissent vides. */
const COUCHES = [-0.25, 0, 0.25]

/** Avant la première peinture dans le navigateur ; le pré-rendu (sans document) n'exécute aucun effet. */
const useAvantPeinture = typeof document === 'undefined' ? useEffect : useLayoutEffect

function Telephone() {
  const corvees: Record<Platform, string> = {
    tiktok: t('Vidéo à réimporter'),
    youtube: t('Titre et miniature à refaire'),
    instagram: t('Légende à recopier'),
    threads: t('Texte à recoller'),
    facebook: t('Reel à republier'),
    podcast: t('Épisode à mettre en ligne'),
    linkedin: t('Post à réécrire'),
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
            <span className="ta-heure">{new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(HEURE)}</span>
          </div>
        </div>
      </div>
      <ul className="ta-notifs">
        {RESEAUX.map(({ platform, name }, i) => (
          <li key={platform} className="ta-notif" style={{ '--i': i } as CSSProperties}>
            <PlatformLogo platform={platform} size={22} />
            <span className="ta-notif-txt">
              <span className="ta-notif-h"><b>{name}</b><small>{t('maintenant')}</small></span>
              <span>{corvees[platform]}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function Probleme() {
  const section = useRef<HTMLElement>(null)
  // Le HTML pré-rendu démarre l'entrée animée au premier affichage, puis React le remplace au montage : l'animation
  // reprend là où elle en était au lieu de repartir de zéro.
  useAvantPeinture(() => {
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0
    section.current?.style.setProperty('--ta-avance', `${-Math.max(0, Math.round(performance.now() - fcp))}ms`)
  }, [])
  const n = RESEAUX.length
  return (
    <section ref={section} className="ta-sec ta-pb" aria-labelledby="ta-pb-titre">
      <div className="ta-wrap ta-pb-in">
        <div className="ta-pb-texte">
          <h1 id="ta-pb-titre">{t('tu postes encore à la main sur {n} réseaux ?', { n })}</h1>
          <p className="ta-pb-lead">{t('Une vidéo, {n} applis à ouvrir, la même légende recopiée {n} fois.', { n })}</p>
        </div>
        <Telephone />
      </div>
    </section>
  )
}
