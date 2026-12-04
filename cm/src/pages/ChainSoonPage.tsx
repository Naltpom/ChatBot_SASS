// Chain Maker (/chain) : présentation seulement, sans appel à l'API, en attendant les automatisations.
import { APPS } from '../core/apps.ts'
import { AppMark } from '../components/Launcher'
import { t } from '../i18n'

const STEPS: [string, string][] = [
  ['Quand', 'Un déclencheur : une publication sort, un commentaire arrive, un compte est à reconnecter…'],
  ['Et si', 'Des conditions : le compte, la plateforme, un mot dans le commentaire…'],
  ['Alors faire', 'Une action : répondre, prévenir quelqu’un, programmer une publication…'],
]

export default function ChainSoonPage() {
  const color = APPS.chain.color
  return (
    <>
      <div className="page-head">
        <div className="row-nw" style={{ gap: 12 }}>
          <AppMark id="chain" size={44} />
          <div>
            <h1 style={{ margin: 0 }}>{APPS.chain.name}</h1>
            <p style={{ margin: 0 }}>{t('Des automatisations simples : quand quelque chose arrive, Chapote s’en occupe.')}</p>
          </div>
        </div>
        <span className="chip-soft" style={{ background: color, color: '#fff' }}>{t('Bientôt')}</span>
      </div>
      <ol className="col" style={{ gap: 12, listStyle: 'none', margin: 0, padding: 0 }}>
        {STEPS.map(([step, text], i) => (
          <li key={step} className="card row-nw" style={{ gap: 14, alignItems: 'flex-start', borderLeft: `4px solid ${color}` }}>
            <span aria-hidden="true" className="strong" style={{ color, minWidth: 20 }}>{i + 1}</span>
            <span className="col" style={{ gap: 4, minWidth: 0 }}>
              <span className="strong" style={{ color }}>{t(step)}</span>
              <span className="small muted">{t(text)}</span>
            </span>
          </li>
        ))}
      </ol>
      <p className="small muted" style={{ margin: 0 }}>{t('Chain Maker est en préparation : vos automatisations s’afficheront ici dès qu’elles seront prêtes.')}</p>
    </>
  )
}
