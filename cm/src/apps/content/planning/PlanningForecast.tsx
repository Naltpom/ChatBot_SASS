// Planning, vue Jour : KPI prédictifs sous chaque publication (bouton « Prévisions », éteint par défaut, retenu sur
// l'appareil). Lecture seule : les prévisions sont écrites par les routines ou le MCP (docs/CM_ROUTINES.md §12).
// Lecture (04/12/2026) : le RÉEL est le gros chiffre coloré (vert mieux que prévu, bleu comme prévu, rouge moins bien),
// la PRÉVISION est en violet (barre de la fourchette, trait du chiffre le plus probable) ; avant l'horizon, « dans 2 j ».
// Mêmes règles que l'app mobile (core/socle/forecast.ts).
import type { CalendarItem, Forecast, ForecastKpi } from '../../../lib/api'
import { PLATFORM_LABEL } from '../../../lib/api'
import { PlatformLogo } from '../../../ui/PlatformLogo'
import { fmtDateTime, short } from '../../../lib/format'
import { t } from '../../../lib/i18n'
import {
  basis, footKey, grid, missingReason, today, HORIZON_LABEL, HORIZON_LONG, HORIZONS, METRIC_LABEL, overall, pct, range, scale, signed, sourceLabel, tone,
  TONE_LABEL, until, type Tone,
} from './forecast-logic'

const n = (v: number) => short(Math.round(v))

function Pill({ tn, pending }: { tn: Tone | null; pending: string }) {
  return <span className={`pv-pill ${tn || 'wait'}`}>{tn === 'good' ? '↑ ' : tn === 'bad' ? '↓ ' : ''}{tn ? t(TONE_LABEL[tn]) : pending}</span>
}

/** Une case « Vues » : réel (ou « dans 2 j »), prévu, barre de la fourchette. */
function ViewTile({ k, max, at }: { k: ForecastKpi | null; max: number; at: string }) {
  if (!k) return <div className="pv-tile wait"><span className="pv-h">—</span></div>
  const tn = tone(k)
  const left = until(at, k.horizon_h)
  return (
    <div className={`pv-tile${k.actual ? '' : ' wait'}`}>
      <span className="pv-h">{t(HORIZON_LONG[k.horizon_h])}</span>
      <span className="pv-top">
        {k.actual
          ? <span className={`pv-real ${tn}`} title={t('Chiffre réel')}>{n(k.actual.value)}</span>
          : <span className="pv-later">{left ? t(left.key, { n: left.n }) : t('en attente')}</span>}
        <span className="pv-exp">{t('prévu ≈ {n}', { n: n(k.mid) })}</span>
      </span>
      <span className="pv-bar" aria-hidden="true">
        <span className="pv-band" style={{ left: `${pct(k.low, max)}%`, width: `${Math.max(1.5, pct(k.high, max) - pct(k.low, max))}%` }} />
        <span className="pv-mid" style={{ left: `${pct(k.mid, max)}%` }} />
        {k.actual && <span className={`pv-dot ${tn}`} style={{ left: `${pct(k.actual.value, max)}%` }} />}
      </span>
      <span className="pv-range">
        {t('fourchette {r}', { r: range({ low: Math.round(k.low), high: Math.round(k.high) }, short) })}
        {k.revised && <> · {t('révisée ≈ {n}', { n: n(k.revised.mid) })}</>}
      </span>
    </div>
  )
}

/** Petite mesure (j'aime, abonnés) : « 12 / prévu 1 », ou « prévu 1 » avant l'horizon. */
function Small({ k }: { k: ForecastKpi | null }) {
  if (!k) return <span className="pv-faint">—</span>
  const r = range({ low: Math.round(k.low), high: Math.round(k.high) }, short)
  const exp = signed(k.metric, k.mid, short)
  if (!k.actual) return <span className="pv-faint" title={t('fourchette {r}', { r })}>{t('prévu {n}', { n: exp })}</span>
  return (
    <span title={t('fourchette {r}', { r })}>
      <b className={`pv-real-s ${tone(k)}`}>{signed(k.metric, k.actual.value, short)}</b>{' '}
      <span className="pv-faint">/ {t('prévu {n}', { n: exp })}</span>
    </span>
  )
}

function One({ item, f }: { item: CalendarItem; f: Forecast }) {
  const rows = grid(f)
  const views = rows.find(r => r.metric === 'views')
  const others = rows.filter(r => r.metric !== 'views')
  const max = views ? scale(views.cells) : 1
  const tn = overall(f)
  const notOut = !!until(item.at, 0)
  const b = basis(f.note)
  const first = views?.cells[0], last = views?.cells[2] || views?.cells[1]
  const now = today({ at: item.at, views: item.kind === 'video' ? item.views : null })
  return (
    <section className="pv-card" aria-label={t('Prévision {platform}', { platform: PLATFORM_LABEL[item.platform] })}>
      <div className="pv-head">
        <PlatformLogo platform={item.platform} size={18} />
        <span className="strong">{PLATFORM_LABEL[item.platform]}</span>
        <span className="grow" />
        <Pill tn={tn} pending={notOut ? t('Pas encore sortie') : t('Chiffres à venir')} />
      </div>
      {notOut && first && last && (
        <p className="pv-say">{t('On attend environ {a} vues le premier jour et {b} au bout d’une semaine (sans doute entre {lo} et {hi}).',
          { a: n(first.mid), b: n(last.mid), lo: n(last.low), hi: n(last.high) })}</p>
      )}
      {views && (
        <div className="pv-sect">
          <span className="pv-label">{t('Vues')}</span>
          {now && (
            <p className="pv-now">
              {t('Aujourd’hui')} : <b>{t('{n} vues', { n: short(now.views) })}</b>{' '}
              <span className="muted">({now.days ? t('J+{n}', { n: now.days }) : t('sortie aujourd’hui')})</span>
            </p>
          )}
          <div className="pv-tiles">{views.cells.map((k, i) => <ViewTile key={i} k={k} max={max} at={item.at} />)}</div>
        </div>
      )}
      {others.length > 0 && (
        <div className="pv-grid">
          <span />{HORIZONS.map(h => <span key={h} className="pv-gh">{HORIZON_LABEL[h]}</span>)}
          {others.map(r => [
            <span key={r.metric} className="pv-gl">{t(METRIC_LABEL[r.metric])}</span>,
            ...r.cells.map((k, i) => <Small key={`${r.metric}${i}`} k={k} />),
          ])}
        </div>
      )}
      <p className="pv-foot">
        {t(footKey(f), { date: f.made_at ? fmtDateTime(f.made_at) : '' })}
        {b ? ` ${t(b.key, { n: b.n })}` : ''}
        {f.source.startsWith('mcp:') ? ` · ${t(sourceLabel(f.source))}` : ''}
      </p>
    </section>
  )
}

/** Légende, une fois par bloc. */
function Legend() {
  return (
    <p className="pv-legend" aria-hidden="true">
      <span><i className="pv-k-band" />{t('fourchette prévue')}</span>
      <span><i className="pv-k-mid" />{t('chiffre le plus probable')}</span>
      <span><i className="pv-k-dot good" />{t('mieux')}</span>
      <span><i className="pv-k-dot normal" />{t('comme prévu')}</span>
      <span><i className="pv-k-dot bad" />{t('moins bien')}</span>
    </p>
  )
}

/** Bloc des prévisions d'une ligne du planning (une vidéo sur une ou plusieurs plateformes). */
export function ForecastBlock({ items }: { items: CalendarItem[] }) {
  const withF = items.filter(i => i.forecast)
  if (!withF.length) return <p className="pv-none">{t(missingReason(items.map(i => i.platform), items[0]?.at))}</p>
  return (
    <div className="pv-block" role="group" aria-label={t('Prévisions')}>
      {withF.map(i => i.forecast && <One key={`${i.kind}-${i.id}`} item={i} f={i.forecast} />)}
      <Legend />
    </div>
  )
}
