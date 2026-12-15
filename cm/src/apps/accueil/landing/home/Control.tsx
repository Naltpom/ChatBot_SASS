import { Icon } from '../../../../ui/ui'
import { t } from '../../../../lib/i18n'
import Inscription from '../../Signup'
import './control.css'

function Brouillon() {
  return (
    <div className="tr-ct-visuel" aria-hidden="true">
      <span className="tr-ct-vignette" />
      <span className="tr-ct-txt">
        <small>{t('Mes brouillons')}</small>
        <b>{t('Les coulisses du tournage')}</b>
        <span className="tr-ct-actions">
          <span className="tr-ct-btn tr-ct-btn-plein"><Icon name="clock" size={16} />{t('Programmer')}</span>
          <span className="tr-ct-btn"><Icon name="trash" size={16} />{t('Supprimer')}</span>
        </span>
      </span>
    </div>
  )
}

/** Objection « je perds la main sur ce qui sort » : réponse, preuve visuelle, puis l'inscription. */
export default function Control() {
  return (
    <section className="tr-sec tr-ct" aria-labelledby="tr-ct-titre">
      <div className="tr-wrap tr-ct-in">
        <div className="tr-ct-texte">
          <h2 id="tr-ct-titre">{t('Rien ne part sans toi.')}</h2>
          <p className="tr-sous">{t('Un brouillon attend que tu le programmes. Enregistre ta publication en brouillon, reprends-la quand tu veux : elle ne part qu’une fois programmée.')}</p>
          <Inscription />
        </div>
        <Brouillon />
      </div>
    </section>
  )
}
