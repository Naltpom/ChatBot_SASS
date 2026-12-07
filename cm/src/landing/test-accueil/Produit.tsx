import { useEffect, useRef, type CSSProperties } from 'react'
import { AppMark } from '../../components/Launcher'
import { BrandMark, Icon } from '../../components/ui'
import { APP_IDS, APPS, type AppDef, type AppId } from '../../core/apps.ts'
import { t } from '../../i18n'
import './produit.css'

const OUVERTE: AppId = 'content'

/** Menu « Tes apps » du lanceur, recomposé avec ses libellés : pastilles, noms et couleurs du registre. */
function Lanceur() {
  const roles: Record<AppId, string> = {
    content: t('Planning, publication et statistiques'),
    community: t('Commentaires, messages et mots-clés'),
    clip: t('Montage de vidéos courtes'),
    chain: t('Automatisations'),
  }
  const acces: Record<AppDef['access'], string | null> = {
    members: null,
    invited: t('Sur invitation'),
    cm_admins: t('Équipe Chapote'),
  }
  return (
    <div className="ta-pd-lanceur">
      <div className="ta-pd-ouvre" aria-hidden="true">
        <AppMark id={OUVERTE} />
        <b>{APPS[OUVERTE].name}</b>
        <Icon name="down" size={14} />
      </div>
      <div className="ta-pd-menu">
        <p id="ta-pd-apps" className="ta-pd-menu-titre">{t('Tes apps')}</p>
        <ul aria-labelledby="ta-pd-apps">
          {APP_IDS.map((id, i) => (
            <li key={id} className={`ta-pd-app${APPS[id].maison ? '' : ' ta-pd-ajout'}${id === OUVERTE ? ' ta-pd-ouverte' : ''}`}
                style={{ '--i': i } as CSSProperties}>
              <AppMark id={id} size={40} />
              <span className="ta-pd-app-txt"><b>{APPS[id].name}</b><small>{roles[id]}</small></span>
              {acces[APPS[id].access] && <span className="ta-pd-acces">{acces[APPS[id].access]}</span>}
              {id === OUVERTE && <><Icon name="check" size={18} /><span className="sr-only">{t('(ouverte)')}</span></>}
            </li>
          ))}
        </ul>
        <div className="ta-pd-reglages" aria-hidden="true">
          <span className="ta-pd-reglages-ic"><Icon name="settings" size={18} /></span>
          {t('Réglages des apps')}
        </div>
      </div>
    </div>
  )
}

export default function Produit() {
  const scene = useRef<HTMLDivElement>(null)
  // Sans observateur ni JavaScript (pré-rendu), ou en mouvement réduit, le menu reste ouvert, sans animation.
  useEffect(() => {
    const el = scene.current
    if (!el || typeof IntersectionObserver === 'undefined' || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    let premier = true
    // Sans seuil de surface : une scène plus haute que l'écran (zoom, petit écran) déclenche aussi.
    const io = new IntersectionObserver(([e]) => {
      if (premier) {
        premier = false
        // L'attente ne cache le menu pré-rendu que si la scène est encore sous l'écran.
        if (!e.isIntersecting && e.boundingClientRect.top >= innerHeight) { el.dataset.etat = 'attente'; return }
      } else if (!e.isIntersecting) return
      el.dataset.etat = 'ouvert'
      io.disconnect()
    }, { rootMargin: '0px 0px -25% 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  return (
    <section className="ta-sec ta-pd" aria-labelledby="ta-pd-titre">
      <div className="ta-wrap ta-pd-in">
        <div className="ta-pd-texte">
          <p className="ta-pd-marque"><BrandMark size={48} /><span>Chapote CM</span></p>
          <h2 id="ta-pd-titre">{t('Toutes tes apps, sous un seul compte.')}</h2>
          <p className="ta-pd-lead">
            {t('{content} et {community} sont ouverts à chaque compte. Les autres apps s’ajoutent au même menu.', {
              content: APPS.content.name, community: APPS.community.name,
            })}
          </p>
        </div>
        <div ref={scene} className="ta-pd-scene">
          <div className="ta-pd-ombre" aria-hidden="true" />
          <Lanceur />
        </div>
      </div>
    </section>
  )
}
