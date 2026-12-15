import { Link } from 'react-router-dom'
import { BrandMark } from '../../../../ui/ui'
import { t } from '../../../../lib/i18n'
import { localPath } from '../../public-links'
import { landingSteps } from '../steps-logic.ts'
import Inscription, { useBeta } from '../../Signup'
import './closing.css'

/** Ce qui suit le clic, au plus trois étapes : en bêta privée, la liste d'attente ; sinon, l'accueil jusqu'à la
 *  première vidéo. */
const ETAPES_MAX = 3

export default function Closing() {
  const etapes = landingSteps(useBeta()).slice(0, ETAPES_MAX)
  return (
    <section className="tr-sec tr-fin" aria-labelledby="tr-fin-titre">
      <div className="tr-wrap">
        <div className="tr-fin-carte">
          <BrandMark size={56} />
          <h2 id="tr-fin-titre">{t('Programme ta prochaine vidéo.')}</h2>
          <ol className="tr-fin-etapes">
            {etapes.map((e, i) => <li key={e.title}><b aria-hidden="true">{i + 1}</b><span><strong>{t(e.title)}</strong>{t(e.text)}</span></li>)}
          </ol>
          <Inscription />
          <Link to={localPath('/connexion')} className="tr-lien tr-visiteur">{t('J’ai déjà un compte')}</Link>
        </div>
      </div>
    </section>
  )
}
