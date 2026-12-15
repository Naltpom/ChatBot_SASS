import type { CSSProperties } from 'react'
import { PLATFORM_LABEL } from '../../../../lib/api.ts'
import { PlatformLogo } from '../../../../ui/PlatformLogo'
import type { Platform } from '../../../../core/socle/platforms.ts'
import { t } from '../../../../lib/i18n'
import type { EtatDemo } from './home-logic.ts'
import './demo-comments.css'

/** Un commentaire par réseau, parmi ceux dont Community Manager lit les commentaires et y répond. */
function commentaires(): { qui: string; av: string; reseau: Platform; texte: string; etiquette: string }[] {
  return [
    { qui: 'Camille K.', av: 'a', reseau: 'youtube', texte: t('C’est quoi le morceau à la fin ?'), etiquette: t('Demande de morceau') },
    { qui: 'Tom V.', av: 'b', reseau: 'instagram', texte: t('Tu publies la suite quand ?'), etiquette: t('Question') },
    { qui: 'Inès R.', av: 'c', reseau: 'facebook', texte: t('Merci pour le tuto, ça marche !'), etiquette: t('Remerciement') },
  ]
}

export default function DemoComments({ etat }: { etat: EtatDemo }) {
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
            <span className="tr-fn-cc-h"><b>{c.qui}</b><PlatformLogo platform={c.reseau} size={14} />{PLATFORM_LABEL[c.reseau]}</span>
            <span>{c.texte}</span>
            <span className="tr-fn-etiquette">{c.etiquette}</span>
          </span>
        </div>
      ))}
    </div>
  )
}
