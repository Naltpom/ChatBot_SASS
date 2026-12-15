import { useState } from 'react'
import type { Catalog, Run } from '../../../core/apps/chain/rules/chain.ts'
import { Empty } from '../../../ui/ui'
import { fmtDayTime } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import { runView, TONE_COLOR } from './journal-logic'
import RunDetail from './RunDetail'

/** Exécutions de la plus récente à la plus ancienne ; une ligne ouverte montre ses étapes. */
export default function RunList({ runs, catalog, more, loadingMore, onMore }: {
  runs: Run[]; catalog: Catalog; more: boolean; loadingMore: boolean; onMore: () => void
}) {
  const [open, setOpen] = useState<number | null>(null)
  if (runs.length === 0) {
    return <Empty title={t('Aucune exécution pour l’instant')} icon="bolt">{t('Chaque déclenchement apparaîtra ici, étape par étape.')}</Empty>
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      <ul className="list col" style={{ gap: 8 }}>
        {runs.map(run => {
          const v = runView(run, catalog, t, fmtDayTime)
          const color = TONE_COLOR[v.tone]
          const isOpen = open === run.id
          return (
            <li key={run.id} className="card col" style={{ gap: 8, borderLeft: `4px solid ${color}` }}>
              <button type="button" className="btn-ghost row-nw" aria-expanded={isOpen}
                      style={{ gap: 10, justifyContent: 'space-between', textAlign: 'left', padding: 0, cursor: 'pointer', font: 'inherit', color: 'inherit' }}
                      onClick={() => setOpen(isOpen ? null : run.id)}>
                <span className="col" style={{ gap: 2, minWidth: 0 }}>
                  <span className="small" style={{ color }}>{v.status}</span>
                  <span className="tiny muted">{[v.at, v.trigger, v.version].join(' · ')}</span>
                  {v.resume && <span className="tiny muted">{v.resume}</span>}
                </span>
                <span className="tiny muted">{isOpen ? t('Masquer') : t('Détails')}</span>
              </button>
              {isOpen && <RunDetail runId={run.id} catalog={catalog} />}
            </li>
          )
        })}
      </ul>
      {more && (
        <div>
          <button type="button" className="btn btn-sm" disabled={loadingMore} onClick={onMore}>{t('Plus anciennes')}</button>
        </div>
      )}
    </div>
  )
}
