import { Link } from 'react-router-dom'
import { ruleCard, type CardTone, type Catalog, type Rule } from '../../../core/apps/chain/rules/chain.ts'
import { t } from '../../../lib/i18n'
import { ruleHref } from './rules-logic'
import '../../../pages/settings/notifications.css'

const TONE_COLOR: Record<CardTone, string> = { ok: 'var(--ok)', muted: 'var(--muted)', danger: 'var(--danger)' }

export default function RuleCard({ rule, catalog, busy, onToggle, onReactivate }: {
  rule: Rule; catalog: Catalog; busy: boolean; onToggle: (enabled: boolean) => void; onReactivate: () => void
}) {
  const c = ruleCard(rule, catalog, t)
  const color = TONE_COLOR[c.tone]
  return (
    <article className="card col" style={{ gap: 8, borderLeft: `4px solid ${color}` }}>
      <div className="row-nw" style={{ gap: 10, alignItems: 'flex-start' }}>
        <div className="col grow" style={{ gap: 4, minWidth: 0 }}>
          <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
            <Link className="strong" to={ruleHref(rule.id)}>{rule.title}</Link>
            <span className="chip-soft" style={{ background: color, color: '#fff' }}>{c.label}</span>
          </span>
          <span className="small">
            {c.summary}
            {c.more.length > 0 && <> <span className="chip-soft" title={c.more.join(' · ')}>{t('+{n}', { n: c.more.length })}</span></>}
          </span>
        </div>
        <input type="checkbox" role="switch" className="nt-switch" checked={c.checked} disabled={busy || c.toggleDisabled}
               aria-label={t('Activer « {title} »', { title: rule.title })} onChange={e => onToggle(e.target.checked)} />
      </div>
      {c.reason && <span className="small" style={{ color }}>{c.reason}</span>}
      {c.toggleHint && <span className="tiny muted">{c.toggleHint}</span>}
      {c.muted && <span className="tiny muted">{c.muted}</span>}
      {c.trial && (
        <span className="tiny muted">
          {c.trial}{c.trialStale && <> · {t('essai d’une version précédente')}</>}
        </span>
      )}
      {c.reactivable && (
        <div>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={onReactivate}>{t('Réactiver')}</button>
        </div>
      )}
    </article>
  )
}
