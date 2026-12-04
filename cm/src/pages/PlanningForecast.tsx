// Planning, vue Jour : KPI prédictifs sous chaque publication (bouton « Prévisions », éteint par défaut, retenu sur
// l'appareil). Lecture seule : les prévisions sont écrites par les routines ou le MCP (docs/CM_ROUTINES.md §12).
import type { CalendarItem, Forecast, ForecastKpi } from '../api'
import { PLATFORM_LABEL } from '../api'
import { PlatformLogo } from '../components/PlatformLogo'
import { fmtDateTime, short } from '../format'
import { t } from '../i18n'
import { grid, HORIZON_LABEL, HORIZONS, METRIC_LABEL, range, sourceLabel, STAGE_LABEL, verdict } from '../forecast-logic'

const VERDICT_MARK = { hit: '✓', over: '↑', under: '↓' } as const
const VERDICT_LABEL = { hit: 'dans la fourchette', over: 'au-dessus de la fourchette', under: 'en dessous de la fourchette' } as const

function Cell({ k }: { k: ForecastKpi | null }) {
  if (!k) return <td className="fc-cell muted">—</td>
  const v = verdict(k)
  return (
    <td className="fc-cell">
      <span className="fc-mid">{short(Math.round(k.mid))}</span>
      <span className="fc-range">{range({ low: Math.round(k.low), high: Math.round(k.high) }, short)}</span>
      {k.revised && <span className="fc-rev" title={t('Révisée après la sortie')}>{t('révisée {n}', { n: short(Math.round(k.revised.mid)) })}</span>}
      {k.actual && v && (
        <span className={`fc-actual ${v}`} title={t(VERDICT_LABEL[v])}>
          {t('réel {n}', { n: short(Math.round(k.actual.value)) })} <span aria-hidden="true">{VERDICT_MARK[v]}</span>
        </span>
      )}
    </td>
  )
}

function One({ item, f }: { item: CalendarItem; f: Forecast }) {
  const rows = grid(f)
  return (
    <div className="fc-one">
      <div className="fc-head tiny">
        <PlatformLogo platform={item.platform} size={14} />
        <span className="strong">{t(STAGE_LABEL[f.stage])}</span>
        <span className="muted">· {t(sourceLabel(f.source))}{f.made_at ? ` · ${fmtDateTime(f.made_at)}` : ''}</span>
      </div>
      {rows.length > 0 && (
        <table className="fc-table" aria-label={t('Prévision {platform}', { platform: PLATFORM_LABEL[item.platform] })}>
          <thead><tr><th scope="col"><span className="sr-only">{t('Mesure')}</span></th>{HORIZONS.map(h => <th key={h} scope="col">{HORIZON_LABEL[h]}</th>)}</tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.metric}><th scope="row">{t(METRIC_LABEL[r.metric])}</th>{r.cells.map((k, i) => <Cell key={i} k={k} />)}</tr>
            ))}
          </tbody>
        </table>
      )}
      {f.note && <p className="tiny muted fc-note">{f.note}</p>}
    </div>
  )
}

/** Bloc des prévisions d'une ligne du planning (une vidéo sur une ou plusieurs plateformes). */
export function ForecastBlock({ items }: { items: CalendarItem[] }) {
  const withF = items.filter(i => i.forecast)
  if (!withF.length) return <p className="tiny muted fc-none">{t('Pas encore de prévision pour cette publication.')}</p>
  return (
    <div className="fc-block" role="group" aria-label={t('Prévisions')}>
      {withF.map(i => <One key={`${i.kind}-${i.id}`} item={i} f={i.forecast!} />)}
    </div>
  )
}
