import type { CSSProperties } from 'react'
import { PLATFORM_LABEL } from '../../api'
import { PlatformLogo } from '../../components/PlatformLogo'
import { t } from '../../i18n'
import type { EtatDemo } from '../test-accueil/fonctions-logic.ts'
import './demo-commentaires.css'

/** Commentaires YouTube : le seul réseau dont Community Manager lit les commentaires aujourd'hui. */
function commentaires() {
  return [
    { qui: 'Camille K.', av: 'a', texte: t('C’est quoi le morceau à la fin ?'), etiquette: t('Demande de morceau') },
    { qui: 'Tom V.', av: 'b', texte: t('Tu publies la suite quand ?'), etiquette: t('Question') },
    { qui: 'Inès R.', av: 'c', texte: t('Merci pour le tuto, ça marche !'), etiquette: t('Remerciement') },
  ]
}

export default function DemoCommentaires({ etat }: { etat: EtatDemo }) {
  return (
    <div className="tr-fn-cm" data-etat={etat}>
      <div className="tr-fn-tete">
        <b>{t('Commentaires')}</b>
        <span className="tr-fn-seg">
          <span className="tr-fn-seg-on">{t('À traiter')}</span><span>{t('Mot-clé')}</span><span>{t('Messages')}</span>
        </span>
      </div>
      {commentaires().map((c, i) => (
        <div key={c.qui} className="tr-fn-cc" style={{ '--i': i } as CSSProperties}>
          <span className={`tr-fn-av tr-fn-av-${c.av}`}>{c.qui[0]}</span>
          <span className="tr-fn-cc-corps">
            <span className="tr-fn-cc-h"><b>{c.qui}</b><PlatformLogo platform="youtube" size={14} />{PLATFORM_LABEL.youtube}</span>
            <span>{c.texte}</span>
            <span className="tr-fn-etiquette">{c.etiquette}</span>
          </span>
        </div>
      ))}
    </div>
  )
}
