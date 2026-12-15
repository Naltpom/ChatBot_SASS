import { t } from '../../../../lib/i18n'
import { FAQ } from '../faq.ts'
import './questions.css'

export default function Questions() {
  return (
    <section id="questions" className="tr-sec tr-qs" aria-labelledby="tr-qs-titre">
      <div className="tr-wrap tr-qs-in">
        <h2 id="tr-qs-titre">{t('Questions fréquentes')}</h2>
        <div className="tr-qs-liste">
          {FAQ.map(([q, r], i) => <details key={q} open={i === 0}><summary>{t(q)}</summary><p>{t(r)}</p></details>)}
        </div>
      </div>
    </section>
  )
}
