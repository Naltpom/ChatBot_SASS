import { t } from '../../i18n'
import { FEATURES } from './content'
import CtaLink from './CtaLink'

function Phone({ src, alt }: { src: string; alt: string }) {
  return (
    <div className="lp-phone">
      <img src={src} alt={alt} width={540} height={978} loading="lazy" decoding="async" />
    </div>
  )
}

export default function Features({ cta }: { cta: string }) {
  return (
    <section id="produit" className="lp-sec" aria-labelledby="lp-produit">
      <div className="lp-wrap">
        <h2 id="lp-produit">{t('Ce que tu gagnes')}</h2>
        <p className="lp-sub">{t('Tout ce qu’il faut pour publier régulièrement, sans jongler entre les applis de chaque réseau.')}</p>
        {FEATURES.map((f, i) => f.img && f.alt ? (
          <div key={f.k} className={`lp-feat lp-rv${i % 2 ? ' rev' : ''}`}>
            <div className="lp-ft"><p className="lp-k">{t(f.k)}</p><h3>{t(f.title)}</h3><p>{t(f.text)}</p></div>
            <div className="lp-shot"><Phone src={f.img} alt={t(f.alt)} /></div>
          </div>
        ) : (
          <div key={f.k} className="lp-more lp-rv">
            <p className="lp-k">{t(f.k)}</p><h3>{t(f.title)}</h3><p>{t(f.text)}</p>
          </div>
        ))}
        <div className="lp-act center"><CtaLink label={cta} /></div>
      </div>
    </section>
  )
}
