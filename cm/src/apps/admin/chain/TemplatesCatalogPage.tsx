// Administration → Catalogue des automates (/admin/automates) : les modèles de Chain Maker rangés par métier, avec
// l'état de chacun pour la personne qui regarde (le catalogue de l'API est le sien).
import { Link } from 'react-router-dom'
import { ApiError } from '../../../lib/api'
import { getChainCatalog } from './api'
import { APPS } from '../../../core/socle/apps.ts'
import type { Catalog, Template } from '../../../core/apps/chain/rules/chain.ts'
import { Empty, Msg, Skeleton } from '../../../ui/ui'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import { templateView, templatesByJob } from './catalog-logic'

/** Sans `app_chain`, l'API refuse le catalogue : la page le dit au lieu d'afficher une erreur. */
const loadCatalog = () => getChainCatalog().then(
  catalog => ({ catalog }),
  (e: unknown) => {
    if (e instanceof ApiError && e.status === 403) return { catalog: null }
    throw e
  },
)

function TemplateCard({ tpl, catalog }: { tpl: Template; catalog: Catalog }) {
  const v = templateView(tpl, catalog, t)
  return (
    <article className="card col" style={{ gap: 6, borderLeft: `4px solid ${v.available ? APPS.chain.color : 'var(--muted)'}` }}>
      <span className="strong">{tpl.title}</span>
      <span className="small">{tpl.description}</span>
      {tpl.gain && <span className="tiny muted">{tpl.gain}</span>}
      <span className="tiny">{t('Briques utilisées : {list}', { list: v.bricks.join(', ') })}</span>
      {v.states.map(s => (
        <span key={s} className="small" style={{ color: v.available ? 'var(--ok)' : 'var(--danger)' }}>{s}</span>
      ))}
      {v.href && <div><Link className="btn btn-sm" to={v.href}>{t('Pré-remplir')}</Link></div>}
    </article>
  )
}

export default function TemplatesCatalogPage() {
  const { data, error } = useLoad(loadCatalog)
  const catalog = data?.catalog
  return (
    <>
      <div className="page-head">
        <div>
          <h1 style={{ margin: 0 }}>{t('Catalogue des automates')}</h1>
          <p style={{ margin: 0 }}>{t('Les modèles de Chain Maker par métier, et ce qui manque pour chacun à votre compte.')}</p>
        </div>
      </div>
      {error && <Msg kind="err">{error}</Msg>}
      {!data && !error && <Skeleton h={110} n={3} />}
      {data && !catalog && <Msg>{t('Chain Maker n’est pas ouvert pour votre compte')}</Msg>}
      {catalog && templatesByJob(catalog).map(job => (
        <section key={job.key} className="col" style={{ gap: 12 }} aria-labelledby={`job-${job.key}`}>
          <h2 id={`job-${job.key}`} style={{ margin: 0 }}>{t(job.label)}</h2>
          {job.templates.length === 0
            ? <Empty title={t('Aucun modèle pour l’instant')} icon="bolt" />
            : job.templates.map(tpl => <TemplateCard key={tpl.key} tpl={tpl} catalog={catalog} />)}
        </section>
      ))}
    </>
  )
}
