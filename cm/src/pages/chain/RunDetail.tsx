import type { CSSProperties } from 'react'
import { getRun } from '../../api/chain'
import type { Catalog } from '../../core/chain.ts'
import { Msg, Skeleton } from '../../components/ui'
import { fmtDayTime } from '../../format'
import { useLoad } from '../../session'
import { t } from '../../i18n'
import { runView, sortSteps, stepView, TONE_COLOR, type StepView } from './journal-logic'

const PRE: CSSProperties = {
  margin: '4px 0 0', padding: 8, borderRadius: 8, background: 'var(--surface-2)', fontFamily: 'var(--mono)',
  fontSize: 12, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 240, overflow: 'auto',
}

function Data({ label, text }: { label: string; text: string | null }) {
  if (!text) return null
  return (
    <details className="tiny">
      <summary>{label}</summary>
      <pre style={PRE}>{text}</pre>
    </details>
  )
}

function StepRow({ s }: { s: StepView }) {
  const color = TONE_COLOR[s.tone]
  return (
    <li className="col" style={{ gap: 4, paddingLeft: 10, borderLeft: `3px solid ${color}` }}>
      <span className="row-nw" style={{ gap: 8, flexWrap: 'wrap' }}>
        <span className="strong small">{s.idx + 1}. {s.brick}</span>
        <span className="tiny muted">{s.version}</span>
        <span className="small" style={{ color }}>{s.status}</span>
      </span>
      {(s.at || s.attempts) && <span className="tiny muted">{[s.at, s.attempts].filter(Boolean).join(' · ')}</span>}
      <Data label={t('Données d’entrée')} text={s.input} />
      <Data label={t('Données de sortie')} text={s.output} />
    </li>
  )
}

/** Détail d'une exécution : son origine, son erreur et chacune de ses étapes. */
export default function RunDetail({ runId, catalog }: { runId: number; catalog: Catalog }) {
  const { data: run, error } = useLoad(() => getRun(runId), [runId])
  if (error) return <Msg kind="err">{error}</Msg>
  if (!run) return <Skeleton h={60} />
  const v = runView(run, catalog, t, fmtDayTime)
  const steps = sortSteps(run.steps ?? []).map(s => stepView(s, catalog, t, fmtDayTime))
  return (
    <div className="col" style={{ gap: 8 }}>
      {v.parent && <span className="tiny muted">{v.parent}</span>}
      {v.error && <Msg kind="err">{v.error}</Msg>}
      {steps.length === 0
        ? <span className="small muted">{t('Aucune étape exécutée.')}</span>
        : <ol className="list col" style={{ gap: 10 }}>{steps.map(s => <StepRow key={s.idx} s={s} />)}</ol>}
    </div>
  )
}
