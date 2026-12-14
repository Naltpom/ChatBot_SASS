// Chain Maker (/chain/:id) : une automatisation, son interrupteur, son webhook, ses exécutions et ses versions.
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  deleteRule, getChainCatalog, getRule, getRuleVersions, getRuns, reactivateRule, setRuleEnabled,
} from '../api'
import { RUNS_PAGE, ruleSentences, type Catalog, type Rule, type RuleVersion } from '../../../core/apps/chain/rules/chain.ts'
import { confirmDialog } from '../../../ui/confirm'
import { Icon, Msg, Skeleton } from '../../../ui/ui'
import { fmtDayTime } from '../../../lib/format'
import { useLoad } from '../../../lib/session'
import { t } from '../../../lib/i18n'
import HookPanel from './HookPanel'
import { hasHookTrigger } from './hooks-logic'
import RuleCard from './RuleCard'
import RunList from './RunList'
import { appendRuns, nextBefore, ruleEditHref, ruleIdOf, versionViews } from './journal-logic'

const loadRule = (id: number) => Promise.all([getRule(id), getChainCatalog(), getRuns(id), getRuleVersions(id)])
  .then(([rule, catalog, runs, versions]) => ({ rule, catalog, runs, versions }))

function Definition({ rule, catalog }: { rule: Rule; catalog: Catalog }) {
  const s = ruleSentences(rule.definition, catalog, t)
  const lines = [t('Quand {x}', { x: s.trigger }), ...s.conditions.map(x => t('si {x}', { x })), ...s.steps.map(x => t('alors {x}', { x }))]
  return (
    <section className="card col" style={{ gap: 6 }} aria-labelledby="chain-definition">
      <h2 id="chain-definition" style={{ margin: 0, fontSize: 16 }}>{t('Ce qu’elle fait')}</h2>
      <ul className="list col" style={{ gap: 4 }}>{lines.map((l, i) => <li key={i} className="small">{l}</li>)}</ul>
    </section>
  )
}

function Versions({ versions, rule, catalog }: { versions: RuleVersion[]; rule: Rule; catalog: Catalog }) {
  if (versions.length === 0) return null
  return (
    <section className="col" style={{ gap: 8 }} aria-labelledby="chain-versions">
      <h2 id="chain-versions" style={{ margin: 0 }}>{t('Versions')}</h2>
      <ul className="list col" style={{ gap: 8 }}>
        {versionViews(versions, rule, catalog, t, fmtDayTime).map(v => (
          <li key={v.version} className="card col" style={{ gap: 4 }}>
            <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
              <span className="strong small">{v.label}</span>
              <span className="tiny muted">{v.at}</span>
              {v.current && <span className="chip-soft">{t('version actuelle')}</span>}
            </span>
            <span className="small">{v.summary}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function RuleView({ id }: { id: number }) {
  const nav = useNavigate()
  const { data, error, setData } = useLoad(() => loadRule(id), [id])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [more, setMore] = useState<boolean | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)

  const act = (run: () => Promise<Rule>) => {
    setBusy(true)
    setErr('')
    run()
      .then(rule => setData(d => (d ? { ...d, rule } : d)))
      .catch(e => setErr(e?.message || t('Erreur')))
      .finally(() => setBusy(false))
  }

  const loadMore = () => {
    if (!data) return
    setLoadingMore(true)
    getRuns(id, nextBefore(data.runs))
      .then(page => { setMore(page.length === RUNS_PAGE); setData(d => (d ? { ...d, runs: appendRuns(d.runs, page) } : d)) })
      .catch(e => setErr(e?.message || t('Erreur')))
      .finally(() => setLoadingMore(false))
  }

  const remove = async () => {
    if (!data) return
    const ok = await confirmDialog({
      message: t('Supprimer « {title} » ?', { title: data.rule.title }),
      confirmLabel: t('Supprimer'), danger: true,
    })
    if (!ok) return
    setBusy(true)
    deleteRule(id).then(() => nav('/chain', { replace: true })).catch(e => { setErr(e?.message || t('Erreur')); setBusy(false) })
  }

  if (error) return <Msg kind="err">{error}</Msg>
  if (!data) return <Skeleton h={110} n={3} />
  const { rule, catalog, runs, versions } = data
  return (
    <>
      <div className="page-head">
        <div className="col" style={{ gap: 4, minWidth: 0 }}>
          <Link className="small" to="/chain"><Icon name="left" size={14} />{t('Chain Maker')}</Link>
          <h1 style={{ margin: 0, overflowWrap: 'anywhere' }}>{rule.title}</h1>
        </div>
        <div className="row-nw" style={{ gap: 8 }}>
          <Link className="btn btn-sm" to={ruleEditHref(id)}><Icon name="edit" size={16} />{t('Modifier')}</Link>
          <button type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={remove}>
            <Icon name="trash" size={16} />{t('Supprimer')}
          </button>
        </div>
      </div>
      {err && <Msg kind="err">{err}</Msg>}
      <div className="col" style={{ gap: 16 }}>
        <RuleCard rule={rule} catalog={catalog} busy={busy}
                  onToggle={enabled => act(() => setRuleEnabled(id, enabled))}
                  onReactivate={() => act(() => reactivateRule(id))} />
        <Definition rule={rule} catalog={catalog} />
        {hasHookTrigger(rule.definition) && <HookPanel rule={rule} catalog={catalog} />}
        <section className="col" style={{ gap: 8 }} aria-labelledby="chain-runs">
          <h2 id="chain-runs" style={{ margin: 0 }}>{t('Exécutions')}</h2>
          <RunList runs={runs} catalog={catalog} more={more ?? runs.length === RUNS_PAGE} loadingMore={loadingMore} onMore={loadMore} />
        </section>
        <Versions versions={versions} rule={rule} catalog={catalog} />
      </div>
    </>
  )
}

export default function RulePage() {
  const id = ruleIdOf(useParams().id)
  if (id === null) {
    return <div className="col"><h1>{t('Page introuvable')}</h1><Link to="/chain">{t('Chain Maker')}</Link></div>
  }
  return <RuleView key={id} id={id} />
}
