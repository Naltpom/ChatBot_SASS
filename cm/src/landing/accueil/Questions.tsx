import { t } from '../../i18n'
import { FAQ_ACCUEIL } from './accueil-logic.ts'
import './questions.css'

export default function Questions() {
  return (
    <section id="questions" className="tr-sec tr-qs" aria-labelledby="tr-qs-titre">
      <div className="tr-wrap tr-qs-in">
        <h2 id="tr-qs-titre">{t('Questions fréquentes')}</h2>
        <div className="tr-qs-liste">
          {FAQ_ACCUEIL.map(([q, r], i) => <details key={q} open={i === 0}><summary>{t(q)}</summary><p>{t(r)}</p></details>)}
        </div>
      </div>
    </section>
  )
}
