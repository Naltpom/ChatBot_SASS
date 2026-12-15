// Évolution jour par jour, une courbe par plateforme, NON empilées : chaque courbe se lit sur l'axe, on compare les
// plateformes d'un coup d'œil. Deux lectures :
//   « Par jour » (gain du jour : vues faites, abonnés gagnés ou perdus) et « Cumul » (total depuis la création des comptes).
// Dessin : courbes lissées (monotones : jamais de bosse inventée entre deux jours), aire en dégradé sous chaque courbe,
// jour sans relevé = pointillé discret entre les deux jours connus (pas de zéro inventé), dernière valeur écrite au
// bout de chaque courbe. Couleurs propres au graphique (--chart-<plateforme>, styles.css) : les couleurs de marque
// de YouTube et d'Instagram se confondaient sur une courbe ; ces teintes passent la vérification daltonisme.
// Légende = boutons (masquer / montrer une plateforme, l'échelle suit). Survol : repère vertical + infobulle (chaque
// plateforme, du plus grand au plus petit, et le total). Vue en tableau à côté.
import { useEffect, useMemo, useRef, useState } from 'react'
import { PLATFORM_LABEL, PLATFORMS, type Platform, type SeriesPoint, type SeriesValues } from '../../../lib/api'
import { num, short, signed } from '../../../lib/format'
import { METRIC_SHORT, metricWord } from '../../../core/socle/planning-actions.ts'
import { locale, t } from '../../../lib/i18n'

const color = (p: Platform) => `var(--chart-${p})`
const PAD_L = 44, PAD_T = 16, PAD_B = 30

export type ChartMode = 'daily' | 'total'
export type ChartMetric = 'views' | 'followers' | 'posts'

// Titre de la carte et nom du graphique (lecteurs d'écran).
export function chartTitle(metric: ChartMetric, mode: ChartMode): string {
  if (metric === 'posts') return mode === 'daily' ? t('Vidéos publiées par jour') : t('Vidéos publiées sur la période')
  if (metric === 'views') return mode === 'daily' ? t('Vues gagnées par jour') : t('Vues cumulées')
  return mode === 'daily' ? t('Abonnés gagnés par jour') : t('Abonnés')
}

type Pt = { x: number; y: number }

// Courbe monotone (Fritsch-Carlson) : lisse, sans dépasser les valeurs des jours voisins.
function smooth(pts: Pt[]): string {
  if (pts.length === 0) return ''
  if (pts.length === 1) return `M${pts[0].x},${pts[0].y}`
  const n = pts.length
  const dx = pts.slice(1).map((p, i) => p.x - pts[i].x)
  const slope = pts.slice(1).map((p, i) => (p.y - pts[i].y) / (dx[i] || 1))
  const m = pts.map((_, i) => (i === 0 ? slope[0] : i === n - 1 ? slope[n - 2]
    : slope[i - 1] * slope[i] <= 0 ? 0 : (slope[i - 1] + slope[i]) / 2))
  for (let i = 0; i < n - 1; i++) {
    if (slope[i] === 0) { m[i] = 0; m[i + 1] = 0; continue }
    const a = m[i] / slope[i], b = m[i + 1] / slope[i]
    const h = a * a + b * b
    if (h > 9) { const k = 3 / Math.sqrt(h); m[i] = k * a * slope[i]; m[i + 1] = k * b * slope[i] }
  }
  let d = `M${pts[0].x},${pts[0].y}`
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3
    d += `C${pts[i].x + h},${pts[i].y + m[i] * h} ${pts[i + 1].x - h},${pts[i + 1].y - m[i + 1] * h} ${pts[i + 1].x},${pts[i + 1].y}`
  }
  return d
}

export default function ViewsChart({ series: all, metric = 'views', mode = 'daily' }:
  { series: SeriesPoint[]; metric?: ChartMetric; mode?: ChartMode }) {
  const field: keyof SeriesValues = mode === 'daily' ? `${metric}_gained` : metric
  // La courbe commence au premier jour qui a une valeur (pas de faux départ à zéro).
  const first = all.findIndex(pt => Object.values(pt.by_platform).some(v => v?.[field] != null))
  const series = first > 0 ? all.slice(first) : all
  // Période choisie plus longue que les relevés : on le dit (la courbe commence au 1er relevé).
  const since = first > 0 ? new Date(all[first].day + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'long' }) : null
  const box = useRef<HTMLDivElement>(null)
  const [w, setW] = useState(720)
  const [hover, setHover] = useState<number | null>(null)
  const [asTable, setAsTable] = useState(false)
  const [hidden, setHidden] = useState<Set<Platform>>(new Set())
  const [focus, setFocus] = useState<Platform | null>(null)
  const H = w < 520 ? 220 : 300

  useEffect(() => {
    if (!box.current) return
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))))
    ro.observe(box.current)
    return () => ro.disconnect()
  }, [asTable])

  const platforms = useMemo(() => PLATFORMS
    .filter(p => series.some(pt => pt.by_platform[p]?.[field] != null)), [series, field])
  const shown = platforms.filter(p => !hidden.has(p))
  const get = (pt: SeriesPoint, p: Platform) => pt.by_platform[p]?.[field] ?? null
  const totals = series.map(pt => {
    const vals = shown.map(p => get(pt, p)).filter((v): v is number => v != null)
    return vals.length ? vals.reduce((a, b) => a + b, 0) : null
  })
  const values = series.flatMap(pt => shown.map(p => get(pt, p))).filter((v): v is number => v != null)
  const maxV = Math.max(1, ...values), minV = Math.min(0, ...values)
  const step = niceStep((maxV - minV) / 4)
  const top = Math.ceil(maxV / step) * step, bottom = Math.floor(minV / step) * step
  // Étiquettes au bout des courbes : jusqu'à 4 plateformes, s'il y a la place (sinon la légende et l'infobulle).
  const endLabels = shown.length <= 4 && w >= 480
  const PAD_R = endLabels ? 64 : 12
  const iw = w - PAD_L - PAD_R, ih = H - PAD_T - PAD_B
  const x = (i: number) => PAD_L + (series.length <= 1 ? iw / 2 : (i / (series.length - 1)) * iw)
  const y = (v: number) => PAD_T + ih - ((v - bottom) / (top - bottom || 1)) * ih
  const fmt = (v: number | null) => (mode === 'daily' && metric === 'followers' ? signed(v) : num(v))
  const fmtShort = (v: number) => (mode === 'daily' && metric === 'followers' && v > 0 ? '+' : '') + short(v)
  const toggle = (p: Platform) => setHidden(h => {
    const next = new Set(h)
    if (next.has(p)) next.delete(p)
    else if (platforms.length - next.size > 1) next.add(p)      // toujours au moins une courbe
    return next
  })

  if (!platforms.length) {
    return (
      <div className="muted small" style={{ height: 200, display: 'grid', placeItems: 'center', textAlign: 'center' }}>
        {metric === 'posts'
          ? t('Aucune vidéo publiée sur la période.')
          : mode === 'daily'
            ? t('La courbe apparaîtra après deux jours de relevés des chiffres de vos comptes.')
            : t('La courbe apparaîtra après le premier relevé des chiffres de vos comptes.')}
      </div>
    )
  }

  // Par plateforme : tronçons de jours connus (courbe + aire), et liaisons en pointillé par-dessus les jours sans relevé.
  const base = y(Math.max(bottom, Math.min(0, top)))
  // « Par jour » : la journée en cours n'est pas finie (quelques vues seulement) : pointillé, pas un vrai creux.
  const todayIso = new Date().toLocaleDateString('sv-SE')
  const lastDay = series.at(-1)?.day
  const partial = mode === 'daily' && series.length > 1 && lastDay != null && lastDay >= todayIso ? series.length - 1 : -1
  const lines = shown.map(p => {
    const runs: { i: number; pt: Pt }[][] = []
    let cur: { i: number; pt: Pt }[] = []
    series.forEach((s, i) => {
      const v = i === partial ? null : get(s, p)
      if (v == null) { if (cur.length) runs.push(cur); cur = []; return }
      cur.push({ i, pt: { x: x(i), y: y(v) } })
    })
    if (cur.length) runs.push(cur)
    const stroke = runs.map(r => smooth(r.map(q => q.pt))).join('')
    const area = runs.filter(r => r.length > 1)
      .map(r => `${smooth(r.map(q => q.pt))}L${r.at(-1)?.pt.x},${base}L${r[0].pt.x},${base}Z`).join('')
    const bridges = runs.slice(1).map((r, k) => {
      const a = runs[k].at(-1)?.pt, b = r[0].pt
      if (!a) return ''
      return `M${a.x},${a.y}L${b.x},${b.y}`
    }).join('')
    const lone = runs.filter(r => r.length === 1).map(r => r[0].pt)
    const last = runs.at(-1)?.at(-1) ?? null
    const now = partial >= 0 ? get(series[partial], p) : null
    const pending = last && now != null ? `M${last.pt.x},${last.pt.y}L${x(partial)},${y(now)}` : ''
    return { p, stroke, area, bridges, lone, last, pending, nowPt: now != null ? { x: x(partial), y: y(now) } : null }
  })

  // Étiquettes de fin : à la hauteur du dernier point, écartées pour ne pas se chevaucher.
  const tags = endLabels
    ? lines.flatMap(({ p, last }) => (last ? [{ p, x: last.pt.x, y: last.pt.y, ty: last.pt.y,
      v: get(series[last.i], p) as number }] : []))
      .sort((a, b) => a.y - b.y)
    : []
  for (let k = 1; k < tags.length; k++) tags[k].ty = Math.max(tags[k].ty, tags[k - 1].ty + 16)
  const lastTag = tags.at(-1)
  const overflow = lastTag ? lastTag.ty - (PAD_T + ih) : 0
  if (overflow > 0) tags.forEach(tg => { tg.ty -= overflow })
  for (let k = tags.length - 2; k >= 0; k--) tags[k].ty = Math.min(tags[k].ty, tags[k + 1].ty - 16)

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const px = e.clientX - r.left
    const i = Math.round(((px - PAD_L) / iw) * (series.length - 1))
    setHover(Math.min(series.length - 1, Math.max(0, i)))
  }
  const label = chartTitle(metric, mode)
  // Vues d'une plateforme qui les nomme autrement (podcast : écoutes) : le mot suit son nom partout.
  const name = (p: Platform) => (metric === 'views' && metricWord(p, 'views') !== METRIC_SHORT.views
    ? t('{platform} · {word}', { platform: PLATFORM_LABEL[p], word: t(metricWord(p, 'views')) }) : PLATFORM_LABEL[p])
  const ticks = Array.from({ length: Math.round((top - bottom) / step) + 1 }, (_, i) => bottom + i * step)
  const fmtDay = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(locale(), { day: 'numeric', month: 'short' })
  const fmtLong = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(locale(), { weekday: 'long', day: 'numeric', month: 'long' })
  // Dates sous l'axe : un pas régulier (en jours) d'au moins ~90 px, compté depuis le dernier jour.
  const nx = Math.max(2, Math.min(series.length, Math.floor(iw / 90) + 1))
  const xStep = Math.max(1, Math.ceil((series.length - 1) / (nx - 1)))
  const xTicks: number[] = []
  for (let i = series.length - 1; i >= 0; i -= xStep) xTicks.unshift(i)
  const anim = `${metric}-${mode}-${shown.join(',')}`
  const tipRows = hover == null ? [] : shown
    .map(p => ({ p, v: get(series[hover], p) }))
    .sort((a, b) => (b.v ?? -Infinity) - (a.v ?? -Infinity))
  const dim = (p: Platform) => (focus && focus !== p ? 0.18 : 1)

  return (
    <div className="col" style={{ gap: 12 }}>
      <div className="row between" style={{ alignItems: 'center' }}>
        <div className="chart-legend" role="group" aria-label={t('Plateformes affichées')}>
          {platforms.map(p => (
            <button key={p} type="button" className="chart-chip" aria-pressed={!hidden.has(p)}
                    onClick={() => toggle(p)} onMouseEnter={() => setFocus(p)} onMouseLeave={() => setFocus(null)}
                    onFocus={() => setFocus(p)} onBlur={() => setFocus(null)}>
              <span className="chart-dot" style={{ background: color(p) }} />{name(p)}
            </button>
          ))}
        </div>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAsTable(v => !v)}>{asTable ? t('Courbe') : t('Tableau')}</button>
      </div>
      {asTable ? (
        <div className="table-wrap" style={{ maxHeight: 300, overflowY: 'auto' }}>
          <table className="data">
            <thead><tr><th scope="col">{t('Jour')}</th>{shown.map(p => <th key={p} scope="col" className="r">{name(p)}</th>)}<th scope="col" className="r">{t('Total')}</th></tr></thead>
            <tbody>
              {series.slice().reverse().map((pt, k) => (
                <tr key={pt.day}><td>{fmtDay(pt.day)}</td>{shown.map(p => <td key={p} className="r">{fmt(get(pt, p))}</td>)}<td className="r">{fmt(totals[series.length - 1 - k])}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="chart" ref={box}>
          <svg role="img" aria-label={t('{label}, par plateforme', { label })} width={w} height={H}
               onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)} style={{ width: w, height: H }}>
            <defs>
              {shown.map(p => (
                <linearGradient key={p} id={`vc-fill-${p}`} x1="0" x2="0" y1="0" y2="1">
                  <stop offset="0%" stopColor={color(p)} stopOpacity={shown.length > 2 ? 0.16 : 0.24} />
                  <stop offset="100%" stopColor={color(p)} stopOpacity={0} />
                </linearGradient>
              ))}
            </defs>
            {ticks.map(tk => (
              <g key={tk}>
                <line x1={PAD_L} x2={w - PAD_R} y1={y(tk)} y2={y(tk)} className={tk === 0 ? 'chart-zero' : 'chart-grid'} />
                <text x={PAD_L - 10} y={y(tk) + 4} textAnchor="end" className="chart-axis">{short(tk)}</text>
              </g>
            ))}
            {xTicks.map(i => (
              <text key={i} x={x(i)} y={H - 8} className="chart-axis"
                    textAnchor={i === 0 && series.length > 1 ? 'start' : i === series.length - 1 && series.length > 1 ? 'end' : 'middle'}>
                {fmtDay(series[i].day)}
              </text>
            ))}
            <g key={anim} className="chart-draw">
              {lines.map(l => (
                <g key={l.p} style={{ opacity: dim(l.p), transition: 'opacity .2s' }}>
                  {l.area && <path d={l.area} fill={`url(#vc-fill-${l.p})`} className="chart-area" />}
                  {l.bridges && <path d={l.bridges} fill="none" stroke={color(l.p)} strokeWidth={1.5} strokeDasharray="2 5" strokeLinecap="round" opacity={0.55} />}
                  <path d={l.stroke} fill="none" stroke={color(l.p)} strokeWidth={2.25} strokeLinejoin="round" strokeLinecap="round" className="chart-line" pathLength={1} />
                  {l.pending && <path d={l.pending} fill="none" stroke={color(l.p)} strokeWidth={1.75} strokeDasharray="2 4" strokeLinecap="round" opacity={0.6} />}
                  {l.nowPt && <circle cx={l.nowPt.x} cy={l.nowPt.y} r={3} fill="var(--surface)" stroke={color(l.p)} strokeWidth={1.5} />}
                  {l.lone.map((pt, k) => <circle key={k} cx={pt.x} cy={pt.y} r={3} fill={color(l.p)} />)}
                  {l.last && <circle cx={l.last.pt.x} cy={l.last.pt.y} r={4} fill={color(l.p)} stroke="var(--surface)" strokeWidth={2} />}
                </g>
              ))}
            </g>
            {tags.map(tg => (
              <g key={tg.p} style={{ opacity: dim(tg.p), transition: 'opacity .2s' }}>
                {Math.abs(tg.ty - tg.y) > 2 && <line x1={tg.x + 5} y1={tg.y} x2={tg.x + 10} y2={tg.ty} stroke="var(--border-strong)" />}
                <text x={tg.x + 12} y={tg.ty + 4} className="chart-tag">{fmtShort(tg.v)}</text>
              </g>
            ))}
            {hover != null && (
              <g pointerEvents="none">
                <line x1={x(hover)} x2={x(hover)} y1={PAD_T} y2={PAD_T + ih} className="chart-cursor" />
                {shown.map(p => {
                  const v = get(series[hover], p)
                  return v == null ? null : <circle key={p} cx={x(hover)} cy={y(v)} r={5} fill={color(p)} stroke="var(--surface)" strokeWidth={2.5} />
                })}
              </g>
            )}
          </svg>
          {hover != null && (
            <div className="chart-tip" style={{
              // À côté du repère, du côté où il y a la place, sans sortir du graphique (téléphone compris).
              left: Math.max(0, Math.min(x(hover) > w / 2 ? x(hover) - 14 - 210 : x(hover) + 14, w - 210)), top: PAD_T,
            }}>
              <div className="chart-tip-day">{fmtLong(series[hover].day)}{hover === partial ? ` · ${t('en cours')}` : ''}</div>
              {tipRows.map(({ p, v }) => (
                <div key={p} className="chart-tip-row">
                  <span className="row" style={{ gap: 8 }}><span className="chart-dot" style={{ background: color(p) }} />{name(p)}</span>
                  <span className={v == null ? 'muted' : 'num'}>{v == null ? t('pas de relevé') : fmt(v)}</span>
                </div>
              ))}
              {shown.length > 1 && (
                <div className="chart-tip-row chart-tip-total">
                  <span>{t('Total')}</span><span className="num">{fmt(totals[hover])}</span>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <p className="tiny muted" style={{ margin: 0 }}>
        {metric === 'posts'
          ? (mode === 'daily'
            ? t('Vidéos mises en ligne chaque jour sur chaque plateforme, programmées par Chapote ou non.')
            : t('Vidéos mises en ligne depuis le début de la période, cumulées jour après jour.'))
          : mode === 'daily'
          ? (metric === 'views'
            ? t('Vues faites chaque jour, toutes vidéos confondues (écart entre deux relevés). Un compte ajouté n’apporte pas son historique.')
            : t('Abonnés gagnés chaque jour, désabonnements déduits.'))
          : (metric === 'views'
            ? t('Total depuis la création de chaque compte : Instagram, YouTube, Threads et Facebook comptent aussi leurs anciennes publications.')
            : t('Nombre d’abonnés de chaque compte, jour par jour.'))}
        {mode === 'daily' ? ` ${metric === 'posts' ? t('Pointillé : journée en cours.') : t('Pointillé : jour sans relevé (le jour suivant porte tout l’écart) ou journée en cours.')}` : ''}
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
