import { Link } from 'react-router-dom'
import { BrandMark } from '../../components/ui'
import { t } from '../../i18n'
import { FEEDBACK, FOUNDER } from './content'
import CtaLink from './CtaLink'

export default function Founder({ cta }: { cta: string }) {
  return (
    <section id="pourquoi" className="lp-sec lp-alt" aria-labelledby="lp-pourquoi">
      <div className="lp-wrap">
        <figure className="lp-founder lr-founder lp-rv">
          <h2 id="lp-pourquoi">{t('Pourquoi Chapote CM')}</h2>
          <blockquote>{FOUNDER.map(p => <p key={p}>{t(p)}</p>)}</blockquote>
          <figcaption><BrandMark size={36} /><span><b>Nathan</b><small>{t('Créateur de Chapote')}</small></span></figcaption>
          <div className="lp-act">
            <CtaLink label={cta} />
            <Link className="lp-link" to={FEEDBACK}>{t('Donner mon avis à Nathan')}</Link>
          </div>
        </figure>
      </div>
    </section>
  )
}
