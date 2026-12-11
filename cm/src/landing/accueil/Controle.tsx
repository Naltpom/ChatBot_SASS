import { Icon } from '../../components/ui'
import { t } from '../../i18n'
import Inscription from './Inscription'
import './controle.css'

function Brouillon() {
  return (
    <div className="tr-ct-visuel" aria-hidden="true">
      <span className="tr-ct-vignette" />
      <span className="tr-ct-txt">
        <small>{t('Proposés depuis le Drive')}</small>
        <b>{t('Les coulisses du tournage')}</b>
        <span className="tr-ct-actions">
          <span className="tr-ct-btn tr-ct-btn-plein"><Icon name="check" size={16} />{t('Vérifier et programmer')}</span>
          <span className="tr-ct-btn">{t('Écarter')}</span>
        </span>
      </span>
    </div>
  )
}

/** Objection « je perds la main sur ce qui sort » : réponse, preuve visuelle, puis l'inscription. */
export default function Controle() {
  return (
    <section className="tr-sec tr-ct" aria-labelledby="tr-ct-titre">
      <div className="tr-wrap tr-ct-in">
        <div className="tr-ct-texte">
          <h2 id="tr-ct-titre">{t('Rien ne part sans toi.')}</h2>
          <p className="tr-sous">{t('Un brouillon attend que tu le programmes. Active les brouillons automatiques sur un dossier Drive : chaque nouvelle vidéo arrive en brouillon, remplie d’après le rangement du dossier, et ne part qu’une fois validée.')}</p>
          <Inscription />
        </div>
        <Brouillon />
      </div>
    </section>
  )
}
