import { Link } from 'react-router-dom'
import { BrandMark } from '../../components/ui'
import { t } from '../../i18n'
import './createur.css'

/** Qui est derrière Chapote CM, dans ses mots : extraits de son texte de l'accueil (pages/Landing.tsx). Aucun avis
 *  d'utilisateur tant qu'il n'y en a pas de réels. */
export default function Createur() {
  return (
    <section className="tr-sec tr-cr" aria-labelledby="tr-cr-titre">
      <div className="tr-wrap">
        <figure className="tr-cr-carte">
          <h2 id="tr-cr-titre">{t('Créé par quelqu’un qui avait le même problème.')}</h2>
          <blockquote>
            <p>{t('« Je me retrouve avec 6 comptes, un planning pour chacun, et les mêmes vidéos en plus. […] Donc l’appli, c’était pour moi. »')}</p>
            <p>{t('« Pour des personnes qui veulent juste partager leur contenu sur leurs réseaux, je cherche la simplicité, l’efficacité et le coût le moins cher pour toi. »')}</p>
          </blockquote>
          <figcaption>
            <BrandMark size={36} />
            <span><b>Nathan</b><small>{t('Créateur de Chapote')}</small></span>
            <Link to="/avis" className="tr-lien">{t('Donner mon avis à Nathan')}&nbsp;→</Link>
          </figcaption>
        </figure>
      </div>
    </section>
  )
}
