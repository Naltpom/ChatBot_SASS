import { Fragment, useEffect, useLayoutEffect, useRef, type CSSProperties } from 'react'
import { PlatformLogo } from '../../components/PlatformLogo'
import type { Platform } from '../../core/platforms.ts'
import { getLang, locale, t } from '../../i18n'
import { useSession } from '../../session'
import { demoNets, type DemoNet } from '../demo-logic.ts'
import { betaNetworkStates } from '../plateformes-logic.ts'
import { notifications, phraseReseaux, podcastEnDernier, repartition } from './accueil-logic.ts'
import Inscription from './Inscription'
import './premier-ecran.css'

const HEURE = new Date(2026, 11, 10, 18, 0)
const RESEAUX = repartition(demoNets(betaNetworkStates()))
/** Réseaux qui reçoivent vraiment la vidéo : la corvée montrée est celle que la page promet d'enlever. */
const NOTIFS = notifications(RESEAUX)
/** Couches intermédiaires du boîtier, entre l'écran et le dos : elles remplissent les coins arrondis que les tranches
 *  droites (inset du rayon) laissent vides. */
const COUCHES = [-0.25, 0, 0.25]

/** Effet synchrone à la première peinture dans le navigateur ; le pré-rendu (sans document) n'exécute aucun effet. */
const useAvantPeinture = typeof document === 'undefined' ? useEffect : useLayoutEffect

function nomsDe(l: readonly DemoNet[]): string {
  const noms = podcastEnDernier(l).map(n => (n.platform === 'podcast' ? t('ton podcast') : n.name))
  return noms.length > 1 ? t('{first} et {last}', { first: noms.slice(0, -1).join(', '), last: noms.at(-1) }) : noms[0] ?? ''
}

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
    <div className="tr-scene" aria-hidden="true">
      <div className="tr-ombre" />
      <div className="tr-tel">
        <div className="tr-tel-dos" />
        {COUCHES.map(z => <div key={z} className="tr-tel-couche" style={{ '--z': z } as CSSProperties} />)}
        <div className="tr-tel-tranche tr-tel-droite" />
        <div className="tr-tel-tranche tr-tel-gauche" />
        <div className="tr-tel-tranche tr-tel-haut" />
        <div className="tr-tel-tranche tr-tel-bas" />
        <div className="tr-tel-avant">
          <div className="tr-ecran">
            <span className="tr-ilot" />
            <span className="tr-heure">{new Intl.DateTimeFormat(locale(), { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(HEURE)}</span>
          </div>
        </div>
      </div>
      <ul className="tr-notifs">
        {NOTIFS.map(({ platform, name }, i) => (
          <li key={platform} className="tr-notif" style={{ '--i': i } as CSSProperties}>
            <PlatformLogo platform={platform} size={22} />
            <span className="tr-notif-txt">
              <span className="tr-notif-h"><b>{name}</b><small>{t('maintenant')}</small></span>
              <span>{corvees[platform]}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Preuves() {
  const { launchStatus } = useSession()
  const liste = launchStatus && !launchStatus.available ? launchStatus.waitlist_count ?? 0 : 0
  return (
    <ul className="tr-pe-preuves">
      <li>{t('Connexion officielle à chaque réseau, sans tes mots de passe')}</li>
      <li>{t('Tes fichiers hébergés en France')}</li>
      {liste > 0 && <li>{t('Bêta privée · {n} personnes déjà sur la liste', { n: liste.toLocaleString(getLang() === 'en' ? 'en-GB' : 'fr-FR') })}</li>}
    </ul>
  )
}

export default function PremierEcran() {
  const section = useRef<HTMLElement>(null)
  // Le HTML pré-rendu démarre l'entrée animée au premier affichage, puis React le remplace au montage : l'animation
  // reprend là où elle en était au lieu de repartir de zéro.
  useAvantPeinture(() => {
    const fcp = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? 0
    section.current?.style.setProperty('--tr-avance', `${-Math.max(0, Math.round(performance.now() - fcp))}ms`)
  }, [])
  return (
    <section ref={section} className="tr-sec tr-pe" aria-labelledby="tr-pe-titre">
      <div className="tr-wrap tr-pe-in">
        <div className="tr-pe-texte">
          <p className="tr-surtitre">{t('Chapote CM · planning de publication')}</p>
          <h1 id="tr-pe-titre" className="tr-pe-titre">
            {t('Tu postes encore\nton contenu à la main\nsur chaque réseau ?').split('\n').map((l, i) => <Fragment key={l}>{i > 0 && ' '}<span>{l}</span></Fragment>)}
          </h1>
          <p className="tr-pe-lead">{t(phraseReseaux(RESEAUX), { direct: nomsDe(RESEAUX.direct), brouillon: nomsDe(RESEAUX.brouillon) })}</p>
          <div className="tr-pe-actions">
            <Inscription />
            <a href="#reseaux" className="tr-secondaire">{t('Voir où part ta vidéo')}</a>
          </div>
          <Preuves />
        </div>
        <Telephone />
      </div>
    </section>
  )
}
