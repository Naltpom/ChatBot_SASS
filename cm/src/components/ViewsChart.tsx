// Évolution jour par jour, une courbe par plateforme (couleurs fixes : TikTok, YouTube, Instagram, Threads, Facebook), NON empilées : chaque
// courbe se lit sur l'axe, on compare les plateformes d'un coup d'œil. Deux lectures :
//   « Par jour » (gain du jour : vues faites, abonnés gagnés ou perdus) et « Cumul » (total depuis la création des comptes).
// Survol : repère vertical + infobulle (chaque plateforme et le total). Légende toujours visible, vue en tableau à côté.
import { useEffect, useMemo, useRef, useState } from 'react'
import { PLATFORM_LABEL, PLATFORMS, type Platform, type SeriesPoint, type SeriesValues } from '../api'
import { num, short, signed } from '../format'
import { locale, t } from '../i18n'

const COLORS: Record<Platform, string> = {
  tiktok: 'var(--tiktok)', youtube: 'var(--youtube)', instagram: 'var(--instagram)', threads: 'var(--threads)', facebook: 'var(--facebook)',
}
const PAD_L = 48, PAD_R = 8, PAD_T = 12, PAD_B = 26

export type ChartMode = 'daily' | 'total'

export default function ViewsChart({ series: all, metric = 'views', mode = 'daily' }:
  { series: SeriesPoint[]; metric?: 'views' | 'followers'; mode?: ChartMode }) {
  const field: keyof SeriesValues = mode === 'daily' ? (metric === 'views' ? 'views_gained' : 'followers_gained') : metric
  // La courbe commence au premier jour qui a une valeur (pas de faux départ à zéro).
  const first = all.findIndex(pt => Object.values(pt.by_platform).some(v => v?.[field] != null))
  const series = first > 0 ? all.slice(first) : all
  // Période choisie plus longue que les relevés : on le dit (la courbe commence au 1er relevé).
  const since = first > 0 ? new Date(all[first].day + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'long' }) : null
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(720)
  const [hover, setHover] = useState<number | null>(null)
  const [asTable, setAsTable] = useState(false)
  const H = w < 520 ? 200 : 260

  useEffect(() => {
    if (!box.current) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))))
    ro.observe(box.current)
    return () => ro.disconnect()
  }, [asTable])

  const platforms = useMemo(() => PLATFORMS
    .filter(p => series.some(pt => pt.by_platform[p]?.[field] != null)), [series, field])
  const get = (pt: SeriesPoint, p: Platform) => pt.by_platform[p]?.[field] ?? null
  const totals = series.map(pt => {
    const vals = platforms.map(p => get(pt, p)).filter((v): v is number => v != null)
    return vals.length ? vals.reduce((a, b) => a + b, 0) : null
  })
  const values = series.flatMap(pt => platforms.map(p => get(pt, p))).filter((v): v is number => v != null)
  const maxV = Math.max(1, ...values), minV = Math.min(0, ...values)
  const step = niceStep((maxV - minV) / 4)
  const top = Math.ceil(maxV / step) * step, bottom = Math.floor(minV / step) * step
  const iw = w - PAD_L - PAD_R, ih = H - PAD_T - PAD_B
  const x = (i: number) => PAD_L + (series.length <= 1 ? iw / 2 : (i / (series.length - 1)) * iw)
  const y = (v: number) => PAD_T + ih - ((v - bottom) / (top - bottom || 1)) * ih
  const fmt = (v: number | null) => (mode === 'daily' && metric === 'followers' ? signed(v) : num(v))

  if (!platforms.length) {
    return (
      <div className="muted small" style={{ height: 200, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
        {mode === 'daily'
          ? t('La courbe apparaîtra après deux jours de relevés des chiffres de vos comptes.')
          : t('La courbe apparaîtra après le premier relevé des chiffres de vos comptes.')}
      </div>
    )
  }

  // Une courbe par plateforme ; un jour sans valeur coupe la ligne (pas de zéro inventé).
  const lines = platforms.map(p => {
    let d = '', open = false
    series.forEach((pt, i) => {
      const v = get(pt, p)
      if (v == null) { open = false; return }
      d += `${open ? 'L' : 'M'}${x(i)},${y(v)}`
      open = true
    })
    return { p, d }
  })

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const px = e.clientX - r.left
    const i = Math.round(((px - PAD_L) / iw) * (series.length - 1))
    setHover(Math.min(series.length - 1, Math.max(0, i)))
  }
  const label = metric === 'views'
    ? (mode === 'daily' ? t('Vues gagnées par jour') : t('Vues cumulées'))
    : (mode === 'daily' ? t('Abonnés gagnés par jour') : t('Abonnés'))
  const ticks = Array.from({ length: Math.round((top - bottom) / step) + 1 }, (_, i) => bottom + i * step)
  const fmtDay = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'short' })

  return (
    <div className="col" style={{ gap: 10 }}>
      <div className="row between">
        <div className="legend">
          {platforms.map(p => <span key={p}><span className="swatch" style={{ background: COLORS[p] }} />{PLATFORM_LABEL[p]}</span>)}
        </div>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAsTable(v => !v)}>{asTable ? t('Courbe') : t('Tableau')}</button>
      </div>
      {asTable ? (
        <div className="table-wrap" style={{ maxHeight: 280, overflowY: 'auto' }}>
          <table className="data">
            <thead><tr><th scope="col">{t('Jour')}</th>{platforms.map(p => <th key={p} scope="col" className="r">{PLATFORM_LABEL[p]}</th>)}<th scope="col" className="r">{t('Total')}</th></tr></thead>
            <tbody>
              {series.slice().reverse().map((pt, k) => (
                <tr key={pt.day}><td>{fmtDay(pt.day)}</td>{platforms.map(p => <td key={p} className="r">{fmt(get(pt, p))}</td>)}<td className="r">{fmt(totals[series.length - 1 - k])}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart" ref={box}>
          <svg role="img" aria-label={t('{label}, par plateforme', { label })} width={w} height={H}
               onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)} style={{ width: w, height: H }}>
            {ticks.map(tk => (
              <g key={tk}>
                <line x1={PAD_L} x2={w - PAD_R} y1={y(tk)} y2={y(tk)} stroke={tk === 0 ? 'var(--border-strong)' : 'var(--surface-2)'} strokeWidth={1} />
                <text x={PAD_L - 8} y={y(tk) + 4} textAnchor="end" fontSize={11} fill="var(--muted)">{short(tk)}</text>
              </g>
            ))}
            {lines.map(l => <path key={l.p} d={l.d} fill="none" stroke={COLORS[l.p]} strokeWidth={2.25} strokeLinejoin="round" strokeLinecap="round" />)}
            {series.length <= 14 && lines.map(l => series.map((pt, i) => {
              const v = get(pt, l.p)
              return v == null ? null : <circle key={l.p + i} cx={x(i)} cy={y(v)} r={2.5} fill={COLORS[l.p]} />
            }))}
            <text x={PAD_L} y={H - 6} fontSize={11} fill="var(--muted)">{fmtDay(series[0].day)}</text>
            <text x={w - PAD_R} y={H - 6} fontSize={11} fill="var(--muted)" textAnchor="end">{fmtDay(series[series.length - 1].day)}</text>
            {hover != null && (
              <g>
                <line x1={x(hover)} x2={x(hover)} y1={PAD_T} y2={PAD_T + ih} stroke="var(--border-strong)" strokeWidth={1} />
                {platforms.map(p => {
                  const v = get(series[hover], p)
                  return v == null ? null : <circle key={p} cx={x(hover)} cy={y(v)} r={4.5} fill={COLORS[p]} stroke="var(--surface)" strokeWidth={2} />
                })}
              </g>
            )}
          </svg>
          {hover != null && (
            <div className="chart-tip" style={{ left: Math.min(Math.max(x(hover) - 80, 0), w - 170), top: 4 }}>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>{fmtDay(series[hover].day)}</div>
              {platforms.map(p => (
                <div key={p} className="row between" style={{ gap: 12 }}>
                  <span className="row" style={{ gap: 6 }}><span className="swatch" style={{ background: COLORS[p] }} />{PLATFORM_LABEL[p]}</span>
                  <span className="num">{fmt(get(series[hover], p))}</span>
                </div>
              ))}
              {platforms.length > 1 && (
                <div className="row between" style={{ gap: 12, borderTop: '1px solid var(--border)', marginTop: 4, paddingTop: 4 }}>
                  <span>{t('Total')}</span><span className="num">{fmt(totals[hover])}</span>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <p className="tiny muted" style={{ margin: 0 }}>
        {mode === 'daily'
          ? (metric === 'views'
            ? t('Vues faites chaque jour, toutes vidéos confondues (écart entre deux relevés). Un compte ajouté n’apporte pas son historique.')
            : t('Abonnés gagnés chaque jour, désabonnements déduits.'))
          : (metric === 'views'
            ? t('Total depuis la création de chaque compte : Instagram, YouTube, Threads et Facebook comptent aussi leurs anciennes publications.')
            : t('Nombre d’abonnés de chaque compte, jour par jour.'))}
        {since ? ` ${t('Chiffres relevés par Chapote depuis le {day} : rien avant cette date.', { day: since })}` : ''}
      </p>
    </div>
  )
}

function niceStep(raw: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(Math.max(raw, 1))))
  const n = raw / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p
}
