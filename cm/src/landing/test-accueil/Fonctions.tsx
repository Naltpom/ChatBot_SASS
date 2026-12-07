import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { AppMark } from '../../components/Launcher'
import { APPS, type AppId } from '../../core/apps.ts'
import { t } from '../../i18n'
import DemoChain from './DemoChain'
import DemoClips from './DemoClips'
import DemoCommentaires from './DemoCommentaires'
import DemoPlanning from './DemoPlanning'
import { DEMOS, demoActive, etatDemo, type Demo, type EtatDemo } from './fonctions-logic.ts'
import './fonctions.css'

const APP_DE: Record<Demo, AppId> = { planning: 'content', commentaires: 'community', clips: 'clip', chain: 'chain' }
const MOUVEMENT_REDUIT = '(prefers-reduced-motion: reduce)'
/** Pas fins : la part visible d'un repère est relue tous les 5 % de sa hauteur, assez pour départager deux voisins. */
const SEUILS = Array.from({ length: 21 }, (_, i) => i / 20)
/** La première démo attend la scène épinglée, entière à l'écran (à l'arrondi près) : sur téléphone, le repère du
 *  planning entre dans la bande observée quand le moniteur est encore sous le bas de l'écran. */
const SCENE_EPINGLEE = 0.98

function suitMouvementReduit(rappel: () => void) {
  const m = matchMedia(MOUVEMENT_REDUIT)
  m.addEventListener('change', rappel)
  return () => m.removeEventListener('change', rappel)
}
const mouvementReduit = () => matchMedia(MOUVEMENT_REDUIT).matches
const sansMouvementReduit = () => false

function legendes(): Record<Demo, [string, string]> {
  return {
    planning: [t('Glisse, c’est programmé.'), t('Pose ta vidéo sur le bon jour du planning : elle part à l’heure sur chacun de tes comptes.')],
    commentaires: [t('Réponds sans changer d’appli.'), t('Les commentaires de tes comptes arrivent au même endroit. Une réponse envoyée, un commentaire de moins à traiter.')],
    clips: [t('Une vidéo longue, des clips courts.'), t('Tu choisis les passages, Clip Maker en fait des vidéos verticales.')],
    chain: [t('Des règles qui tournent seules.'), t('Quand une vidéo décolle, Chain Maker te prévient.')],
  }
}

function Panneau({ demo, etat }: { demo: Demo; etat: EtatDemo }) {
  const app = APP_DE[demo]
  return (
    <div className="ta-fn-panneau" data-demo={demo} data-etat={etat}>
      <div className="ta-fn-app"><AppMark id={app} size={18} /><b>{APPS[app].name}</b></div>
      {demo === 'planning' ? <DemoPlanning etat={etat} />
        : demo === 'commentaires' ? <DemoCommentaires etat={etat} />
        : demo === 'clips' ? <DemoClips etat={etat} />
        : <DemoChain etat={etat} />}
    </div>
  )
}

function Moniteur({ children }: { children: ReactNode }) {
  return (
    <div className="ta-fn-moniteur" aria-hidden="true">
      <div className="ta-fn-sol" />
      <div className="ta-fn-objet">
        <div className="ta-fn-socle" />
        <div className="ta-fn-socle-bord" />
        <div className="ta-fn-cou" />
        <div className="ta-fn-cou-cote" />
        <div className="ta-fn-boitier">
          <div className="ta-fn-dos" />
          <div className="ta-fn-couche" />
          <div className="ta-fn-tranche ta-fn-droite" />
          <div className="ta-fn-tranche ta-fn-gauche" />
          <div className="ta-fn-tranche ta-fn-haut" />
          <div className="ta-fn-tranche ta-fn-bas" />
          <div className="ta-fn-dalle"><div className="ta-fn-ecran">{children}</div></div>
        </div>
      </div>
    </div>
  )
}

/** Mouvement réduit : chaque démo sous sa légende, dans son état final, sans épinglage ni observateur. */
function Empilees() {
  const textes = legendes()
  return (
    <ol className="ta-wrap ta-fn-liste">
      {DEMOS.map(d => (
        <li key={d} className="ta-fn-etape">
          <div className="ta-fn-legende"><h3>{textes[d][0]}</h3><p>{textes[d][1]}</p></div>
          <Moniteur><Panneau demo={d} etat="fin" /></Moniteur>
        </li>
      ))}
    </ol>
  )
}

/** Écran épinglé pendant la traversée de la section ; un repère invisible par démo dit laquelle montrer. Rendu
 *  serveur et page sans script : aucune démo active, la légende et l'écran du planning au repos. */
function Epinglee() {
  const [actif, setActif] = useState(-1)
  const [vu, setVu] = useState(false)
  const reperes = useRef<HTMLDivElement>(null)
  const scene = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = scene.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(([e]) => {
      if (e.intersectionRatio < SCENE_EPINGLEE) return
      setVu(true)
      io.disconnect()
    }, { threshold: SCENE_EPINGLEE })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  useEffect(() => {
    const el = reperes.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const cibles = Array.from(el.children)
    const visibles = cibles.map(() => 0)
    // Bande au milieu de l'écran : un repère compte par la hauteur qu'il y occupe, en pixels, comparable d'un repère
    // à l'autre quelle que soit sa taille.
    const io = new IntersectionObserver(entrees => {
      for (const e of entrees) visibles[cibles.indexOf(e.target)] = e.isIntersecting ? e.intersectionRect.height : 0
      setActif(prec => demoActive(visibles, prec))
    }, { rootMargin: '-30% 0px -30% 0px', threshold: SEUILS })
    for (const c of cibles) io.observe(c)
    return () => io.disconnect()
  }, [])
  const montre = vu ? actif : -1
  const textes = legendes()
  return (
    <div className="ta-wrap ta-fn-piste">
      <div ref={reperes} className="ta-fn-reperes">
        {DEMOS.map(d => <div key={d} />)}
      </div>
      <div ref={scene} className="ta-fn-scene" data-demo={DEMOS[montre]}>
        <ol className="ta-fn-legendes">
          {DEMOS.map((d, i) => (
            <li key={d} className={i === Math.max(montre, 0) ? 'ta-fn-legende ta-fn-legende-on' : 'ta-fn-legende'}>
              <h3>{textes[d][0]}</h3><p>{textes[d][1]}</p>
            </li>
          ))}
        </ol>
        <Moniteur>
          <div className="ta-fn-plan">
            {DEMOS.map((d, i) => <Panneau key={d} demo={d} etat={etatDemo(i, montre)} />)}
          </div>
        </Moniteur>
      </div>
    </div>
  )
}

export default function Fonctions() {
  const reduit = useSyncExternalStore(suitMouvementReduit, mouvementReduit, sansMouvementReduit)
  return (
    <section className="ta-sec ta-fn" aria-labelledby="ta-fn-titre">
      <div className="ta-wrap">
        <h2 id="ta-fn-titre">{t('Ta semaine de vidéos, sur un seul écran.')}</h2>
      </div>
      {reduit ? <Empilees /> : <Epinglee />}
    </section>
  )
}
