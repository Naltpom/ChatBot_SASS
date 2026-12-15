import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AppMark } from '../../../../shell/Launcher'
import { APPS, type AppId } from '../../../../core/socle/apps.ts'
import { t } from '../../../../lib/i18n'
import { useAfterHydration } from '../../../../hydration'
import type { EtatDemo } from './home-logic.ts'
import DemoCommentaires from './DemoComments'
import DemoPlanning from './DemoPlanning'
import './features.css'

/** Sans observateur ou en mouvement réduit (et au pré-rendu, jusqu'à la reprise de la page), la démo est posée dans
 *  son état final. */
const animable = () => typeof IntersectionObserver !== 'undefined' && !matchMedia('(prefers-reduced-motion: reduce)').matches

/** La démo se joue une fois, quand sa fenêtre est assez à l'écran pour être suivie. */
function useJoue() {
  const fenetre = useRef<HTMLDivElement>(null)
  const anime = useAfterHydration(animable, false)
  const [joue, setJoue] = useState(false)
  useEffect(() => {
    const el = fenetre.current
    if (!el || !anime) return
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return
      setJoue(true)
      io.disconnect()
    }, { threshold: 0.6 })
    io.observe(el)
    return () => io.disconnect()
  }, [anime])
  const etat: EtatDemo = !anime ? 'fin' : joue ? 'joue' : 'repos'
  return { fenetre, etat }
}

function Bloc({ id, app, titre, texte, demo, inverse = false }: {
  id: string; app: AppId; titre: string; texte: ReactNode; demo: (etat: EtatDemo) => ReactNode; inverse?: boolean
}) {
  const { fenetre, etat } = useJoue()
  return (
    <section className={inverse ? 'tr-fn-bloc tr-fn-inverse' : 'tr-fn-bloc'} aria-labelledby={id}>
      <div className="tr-fn-legende">
        <p className="tr-fn-marque"><AppMark id={app} size={22} /><span>{APPS[app].name}</span></p>
        <h2 id={id}>{titre}</h2>
        <p>{texte}</p>
      </div>
      <div ref={fenetre} className="tr-fn-fenetre" aria-hidden="true">{demo(etat)}</div>
    </section>
  )
}

export default function Features() {
  return (
    <div id="fonctions" className="tr-sec tr-fn">
      <div className="tr-wrap tr-fn-in">
        <Bloc id="tr-fn-planning" app="content" titre={t('Choisis l’heure, c’est programmé.')}
              texte={t('Programme ta vidéo pour jeudi : elle part jeudi à l’heure choisie, même ordinateur éteint. Chaque publication montre son statut sur chaque réseau, jour par jour.')}
              demo={etat => <DemoPlanning etat={etat} />} />
        <Bloc id="tr-fn-commentaires" app="community" inverse titre={t('Tes commentaires, rangés au même endroit.')}
              texte={t('Les commentaires de YouTube, Instagram, Threads et Facebook arrivent dans une seule liste. Tu les lis, tu y réponds, tu les ranges par étiquettes et tu ouvres la vidéo d’un geste.')}
              demo={etat => <DemoCommentaires etat={etat} />} />
      </div>
    </div>
  )
}
