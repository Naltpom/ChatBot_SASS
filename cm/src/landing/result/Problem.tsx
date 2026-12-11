// Le problème, dit avec les mots du fondateur ; sa phrase sert de preuve tant qu'il n'y a pas d'avis de bêta-testeurs.
import { BrandMark } from '../../components/ui'
import { t } from '../../i18n'

export default function Problem() {
  return (
    <section className="lp-sec lp-alt" aria-labelledby="lr-probleme">
      <div className="lp-wrap lr-split">
        <div className="lp-rv">
          <h2 id="lr-probleme">{t('Six comptes, six plannings, les mêmes vidéos.')}</h2>
          <p className="lp-sub">{t('Chaque réseau a son appli, son planning et ses statistiques. Avec Chapote CM, tu envoies ta vidéo une fois, tu suis un seul planning et tu retrouves tes chiffres au même endroit.')}</p>
        </div>
        <figure className="lr-quote lp-rv">
          <blockquote><p>{t('« 6 comptes, un planning pour chacun, et les mêmes vidéos à publier partout. Alors j’ai fait l’appli pour moi. »')}</p></blockquote>
          <figcaption>
            <BrandMark size={32} />
            <span><b>Nathan</b><small>{t('Créateur de Chapote')} · <a href="#pourquoi">{t('Son histoire')}</a></small></span>
          </figcaption>
        </figure>
      </div>
    </section>
  )
}
