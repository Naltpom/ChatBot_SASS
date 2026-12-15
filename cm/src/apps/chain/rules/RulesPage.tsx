// Chain Maker (/chain) : les automatisations de la personne, activables d'ici ; liste vide : les modèles utilisables ;
// secrets du tiroir en bas de page.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getChainCatalog, getRules, reactivateRule, setRuleEnabled } from '../api'
import { sortRules, type Catalog, type Rule, type Template } from '../../../core/apps/chain/rules/chain.ts'
import { APPS } from '../../../core/socle/apps.ts'
import { AppMark } from '../../../shell/Launcher'
import { Empty, Icon, Msg, Skeleton } from '../../../ui/ui'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import RuleCard from './RuleCard'
import SecretsPanel from './SecretsPanel'
import { offeredTemplates, replaceRule, templateHref } from './rules-logic'

const loadAll = () => Promise.all([getRules(), getChainCatalog()]).then(([rules, catalog]) => ({ rules, catalog }))

function TemplateCard({ tpl }: { tpl: Template }) {
  return (
    <article className="card col" style={{ gap: 6, borderLeft: `4px solid ${APPS.chain.color}` }}>
      <span className="strong">{tpl.title}</span>
      <span className="small">{tpl.description}</span>
      {tpl.gain && <span className="tiny muted">{tpl.gain}</span>}
      <div><Link className="btn btn-sm" to={templateHref(tpl.key)}>{t('Pré-remplir')}</Link></div>
    </article>
  )
}

function EmptyList({ catalog, rules }: { catalog: Catalog; rules: Rule[] }) {
  const templates = offeredTemplates(rules, catalog)
  return (
    <>
      <Empty title={t('Aucune automatisation pour l’instant')} icon="bolt">
        {t('Quand quelque chose arrive, Chapote s’en occupe : partez d’un modèle ou d’une page blanche.')}
      </Empty>
      {templates.length > 0 && (
        <section className="col" style={{ gap: 12 }} aria-labelledby="chain-templates">
          <h2 id="chain-templates" style={{ margin: 0 }}>{t('Modèles')}</h2>
          {templates.map(tpl => <TemplateCard key={tpl.key} tpl={tpl} />)}
        </section>
      )}
    </>
  )
}

export default function RulesPage() {
  const { data, error, setData } = useLoad(loadAll)
  const [busy, setBusy] = useState<number | null>(null)
  const [err, setErr] = useState('')

  const act = (id: number, run: () => Promise<Rule>) => {
    setBusy(id)
    setErr('')
    run()
      .then(rule => setData(d => (d ? { ...d, rules: replaceRule(d.rules, rule) } : d)))
      .catch(e => setErr(e?.message || t('Erreur')))
      .finally(() => setBusy(null))
  }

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
        <Link className="btn btn-sm btn-primary" to="/chain/new"><Icon name="plus" size={16} />{t('Nouvelle automatisation')}</Link>
      </div>
      {error && <Msg kind="err">{error}</Msg>}
      {err && <Msg kind="err">{err}</Msg>}
      {!data && !error && <Skeleton h={110} n={3} />}
      {data && data.rules.length === 0 && <EmptyList catalog={data.catalog} rules={data.rules} />}
      {data && data.rules.length > 0 && (
        <div className="col" style={{ gap: 12 }}>
          {sortRules(data.rules, data.catalog).map(rule => (
            <RuleCard key={rule.id} rule={rule} catalog={data.catalog} busy={busy === rule.id}
                      onToggle={enabled => act(rule.id, () => setRuleEnabled(rule.id, enabled))}
                      onReactivate={() => act(rule.id, () => reactivateRule(rule.id))} />
          ))}
        </div>
      )}
      {data && <SecretsPanel />}
    </>
  )
}
