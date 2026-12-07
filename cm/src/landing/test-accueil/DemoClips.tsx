import type { CSSProperties } from 'react'
import { t } from '../../i18n'
import type { EtatDemo } from './fonctions-logic.ts'
import './demo-clips.css'

/** Durée de la vidéo et bornes des clips en secondes, avec leur affichage au format des pages de Clip Maker. Écrits en
 *  toutes lettres : importer le formateur de core/clip.ts ferait sortir ce module dans un morceau partagé avec Clip Maker. */
const DUREE = { s: 5025, texte: '1:23:45' }
const CLIPS = [
  { debut: 754, fin: 788, texte: '12:34 → 13:08' },
  { debut: 2410, fin: 2452, texte: '40:10 → 40:52' },
  { debut: 4105, fin: 4131, texte: '1:08:25 → 1:08:51' },
]

export default function DemoClips({ etat }: { etat: EtatDemo }) {
  const titres = [t('Le réglage oublié'), t('La question du live'), t('Avant, après')]
  return (
    <div className="ta-fn-cl" data-etat={etat}>
      <div className="ta-fn-tete">
        <b>{t('Live du dimanche')}</b>
        <span className="ta-fn-duree">{DUREE.texte}</span>
      </div>
      <div className="ta-fn-frise">
        {CLIPS.map((c, i) => (
          <span key={c.debut} className="ta-fn-passage"
                style={{ '--a': c.debut / DUREE.s, '--l': (c.fin - c.debut) / DUREE.s, '--i': i } as CSSProperties} />
        ))}
        <span className="ta-fn-lu"><span className="ta-fn-lecture" /></span>
      </div>
      <div className="ta-fn-cl-h">
        <b>{t('{n} clips', { n: CLIPS.length })}</b>
        <span className="ta-fn-cl-btn">{t('Nouvelle sélection')}</span>
      </div>
      <ol className="ta-fn-clips">
        {CLIPS.map((c, i) => (
          <li key={c.debut} className="ta-fn-clip" style={{ '--a': c.debut / DUREE.s, '--i': i } as CSSProperties}>
            <span className="ta-fn-clip-vig"><span className="ta-fn-rang">#{i + 1}</span><span className="ta-fn-st" /></span>
            <b>{titres[i]}</b>
            <small>{c.texte}</small>
          </li>
        ))}
      </ol>
    </div>
  )
}
