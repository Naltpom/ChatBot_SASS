// Clip Maker : fiche d'une vidéo (vignette, chiffres, licence) et courbe des moments les plus revus, avec les clips
// choisis en bandes de couleur. Servies par la feuille de lancement et la page d'un projet.
import type { ReactNode } from 'react'
import { Pill } from '../../../pages/admin/shared'
import { t } from '../../../lib/i18n'
import { fmtCount, fmtTime, heatmapPath, isFreeLicense, licenseLabel, type Clip, type Source } from '../../../core/apps/clip/jobs/clip.ts'

const HEAT_W = 600
const HEAT_H = 70
const PEAKS_SHOWN = 5
const TICKS = [0, 0.25, 0.5, 0.75, 1]

/** Courbe « moments les plus revus » de YouTube. Étirée à la largeur de l'écran : les pics sont des traits de longueur
 *  nulle à bouts ronds dont l'épaisseur ne suit pas l'étirement, pour rester des points ronds. */
export function Heatmap({ source, clips = [], onPick }: { source: Source; clips?: Clip[]; onPick?: (c: Clip) => void }) {
  const hm = source.heatmap || []
  const dur = source.duration || (hm.at(-1)?.[1] ?? 0)
  if (!dur || (!hm.length && !clips.length)) return null
  const peaks = (source.peaks || []).slice(0, PEAKS_SHOWN)
  return (
    <figure className="pc-heat">
      <svg viewBox={`0 0 ${HEAT_W} ${HEAT_H}`} preserveAspectRatio="none" role="img"
           aria-label={hm.length
             ? t('Courbe des moments les plus revus ; pics à {times}', { times: peaks.map(p => fmtTime(p.t)).join(', ') || '–' })
             : t('Position des clips dans la vidéo')}>
        {clips.map(c => (
          <rect key={c.id} x={c.start / dur * HEAT_W} width={Math.max(2, (c.end - c.start) / dur * HEAT_W)} y={0} height={HEAT_H}
                className="pc-heat-clip" onClick={() => onPick?.(c)}><title>{`${c.title} (${fmtTime(c.start)}–${fmtTime(c.end)})`}</title></rect>
        ))}
        {hm.length > 0 && <path d={heatmapPath(hm, dur, HEAT_W, HEAT_H)} className="pc-heat-area" />}
        {peaks.map(p => {
          const x = p.t / dur * HEAT_W, y = HEAT_H - p.value * (HEAT_H - 4)
          return <line key={p.t} x1={x} y1={y} x2={x} y2={y} className="pc-heat-peak"><title>{t('Pic à {time}', { time: fmtTime(p.t) })}</title></line>
        })}
      </svg>
      <figcaption className="pc-heat-axis tiny muted">
        {TICKS.map(f => <span key={f}>{fmtTime(f * dur)}</span>)}
      </figcaption>
      <span className="tiny muted">{hm.length ? t('Moments les plus revus') : t('Clips dans la vidéo')}{clips.length > 0 && ` · ${t('bandes = clips')}`}</span>
    </figure>
  )
}

export function LicenseBadge({ license }: { license?: string | null }) {
  const l = licenseLabel(license)
  if (!l) return <Pill tone="warn">{t('Licence inconnue')}</Pill>
  return <Pill tone={isFreeLicense(license) ? 'ok' : 'muted'}>{t(l)}</Pill>
}

/** Fiche courte d'une vidéo : vignette, titre, chaîne, chiffres, licence. */
export function SourceCard({ source, thumb, children }: { source: Source; thumb?: string | null; children?: ReactNode }) {
  const img = thumb || source.thumbnail
  return (
    <div className="pc-src">
      {img ? <img className="pc-src-img" src={img} alt="" loading="lazy" /> : <span className="pc-src-img pc-src-noimg" aria-hidden="true">▶</span>}
      <div className="col" style={{ gap: 6, minWidth: 0 }}>
        <span className="strong pc-clamp2">{source.title || source.file_name || source.url}</span>
        <span className="small muted ellipsis">{[source.channel, source.extractor && source.extractor !== 'Youtube' ? source.extractor : null].filter(Boolean).join(' · ')}</span>
        <span className="row" style={{ gap: 6 }}>
          {source.duration != null && <span className="adm-tag">{fmtTime(source.duration)}</span>}
          {source.views != null && <span className="adm-tag">{t('{n} vues', { n: fmtCount(source.views) })}</span>}
          {source.likes != null && <span className="adm-tag">{t('{n} j’aime', { n: fmtCount(source.likes) })}</span>}
          <LicenseBadge license={source.license} />
        </span>
        {children}
      </div>
    </div>
  )
}
