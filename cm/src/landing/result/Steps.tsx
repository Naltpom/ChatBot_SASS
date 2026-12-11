import { t } from '../../i18n'
import type { Step } from '../etapes-logic.ts'
import CtaLink from './CtaLink'

export default function Steps({ steps, beta, cta }: { steps: readonly Step[]; beta: boolean; cta: string }) {
  return (
    <section id="etapes" className="lp-sec" aria-labelledby="lp-etapes">
      <div className="lp-wrap">
        <h2 id="lp-etapes">{t('Comment ça marche')}</h2>
        <p className="lp-sub">{beta
          ? t('Pendant la bêta privée, les places s’ouvrent par petits groupes. Ensuite, Chapote CM te guide jusqu’à ta première vidéo.')
          : t('Chapote CM te guide jusqu’à ta première vidéo.')}</p>
        <ol className="lp-steps lr-steps lp-rv">
          {steps.map((s, i) => <li key={s.title}><b aria-hidden="true">{i + 1}</b><h3>{t(s.title)}</h3><p>{t(s.text)}</p></li>)}
        </ol>
        <div className="lp-act center"><CtaLink label={cta} /></div>
      </div>
    </section>
  )
}
