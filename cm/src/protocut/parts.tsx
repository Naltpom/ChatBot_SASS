// Proto Cut : pièces partagées par l'accueil et la page d'un projet (courbe d'audience, réglages d'un découpage,
// fiche d'une vidéo, rafraîchissement).
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Seg } from '../components/ui'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import { suggest, type Clip, type CostSummary, type Layout, type Options, type Source, type Style, type SuggestCost } from './api'
import { DURATIONS, LAYOUT_LABEL, MODEL_LABEL, STYLE_LABEL, autoClips, fmtUsd, durationIndex, fmtCount, fmtTime, heatmapPath, isFreeLicense, licenseLabel } from './logic'

/** Rappelle `fn` toutes les `ms` tant que `active` (et l'onglet visible). */
export function usePoll(fn: () => void, active: boolean, ms = 2000) {
  const f = useRef(fn)
  f.current = fn
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => { if (document.visibilityState === 'visible') f.current() }, ms)
    return () => clearInterval(id)
  }, [active, ms])
}

/** Courbe « moments les plus revus » de YouTube, avec les clips choisis en bandes de couleur. */
export function Heatmap({ source, clips = [], onPick }: { source: Source; clips?: Clip[]; onPick?: (c: Clip) => void }) {
  const hm = source.heatmap || []
  const dur = source.duration || (hm.length ? hm[hm.length - 1][1] : 0)
  if (!dur || (!hm.length && !clips.length)) return null
  const W = 600, H = 70
  return (
    <figure className="pc-heat">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
           aria-label={hm.length ? 'Courbe des moments les plus revus de la vidéo' : 'Position des clips dans la vidéo'}>
        {clips.map(c => (
          <rect key={c.id} x={c.start / dur * W} width={Math.max(2, (c.end - c.start) / dur * W)} y={0} height={H}
                className="pc-heat-clip" onClick={() => onPick?.(c)}><title>{`${c.title} (${fmtTime(c.start)}–${fmtTime(c.end)})`}</title></rect>
        ))}
        {hm.length > 0 && <path d={heatmapPath(hm, dur, W, H)} className="pc-heat-area" />}
        {(source.peaks || []).slice(0, 5).map(p => <circle key={p.t} cx={p.t / dur * W} cy={H - p.value * (H - 2)} r={3.5} className="pc-heat-peak" />)}
      </svg>
      <figcaption className="row-nw tiny muted" style={{ justifyContent: 'space-between' }}>
        <span>0:00</span>
        <span>{hm.length ? 'Moments les plus revus' : 'Clips dans la vidéo'}{clips.length > 0 && ' · bandes = clips'}</span>
        <span>{fmtTime(dur)}</span>
      </figcaption>
    </figure>
  )
}

export function LicenseBadge({ license }: { license?: string | null }) {
  const l = licenseLabel(license)
  if (!l) return <Pill tone="warn">Licence inconnue</Pill>
  return <Pill tone={isFreeLicense(license) ? 'ok' : 'muted'}>{l}</Pill>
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
          {source.views != null && <span className="adm-tag">{fmtCount(source.views)} vues</span>}
          {source.likes != null && <span className="adm-tag">{fmtCount(source.likes)} j'aime</span>}
          <LicenseBadge license={source.license} />
        </span>
        {children}
      </div>
    </div>
  )
}

/** Réglages d'un découpage : nombre de clips, durées, style des sous-titres, cadrage, consigne pour Claude. */
export function OptionsForm({ value, onChange, withInstructions = true, duration, source, jobId, onCost }: {
  value: Options; onChange: (o: Options) => void; withInstructions?: boolean; duration?: number | null
  /** Fiche de la vidéo : bouton « Idées de l'IA » pour la consigne. */
  source?: Source | null
  /** Projet déjà créé (« Nouvelle sélection ») : le coût des idées lui est rattaché. */
  jobId?: string
  onCost?: (c: SuggestCost) => void
}) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const di = durationIndex(value.min_sec, value.max_sec)
  return (
    <div className="col" style={{ gap: 14 }}>
      <div className="field">Nombre de clips
        <Seg label="Nombre de clips" value={value.clips} options={[[0, 'Auto'], [3, '3'], [5, '5'], [8, '8'], [12, '12']]} onChange={clips => set({ clips })} />
        {value.clips === 0 && (
          <span className="field-hint">{duration
            ? `Selon la durée : ${autoClips(duration, value.min_sec)} clip${autoClips(duration, value.min_sec) > 1 ? 's' : ''} au plus pour cette vidéo (${fmtTime(duration)}). Claude ne garde que les moments qui le méritent.`
            : 'Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.'}</span>
        )}
      </div>
      <div className="field">Durée de chaque clip
        <Seg label="Durée de chaque clip" value={di < 0 ? 'autre' : String(di)}
             options={[...DURATIONS.map(([l], i) => [String(i), l] as [string, string]), ...(di < 0 ? [['autre', `${value.min_sec}–${value.max_sec} s`] as [string, string]] : [])]}
             onChange={v => { const d = DURATIONS[Number(v)]; if (d) set({ min_sec: d[1], max_sec: d[2] }) }} />
      </div>
      <div className="field">Sous-titres
        <Seg<Style> label="Style des sous-titres" value={value.style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => set({ style })} />
        <StylePreview style={value.style} />
      </div>
      <div className="field">Cadrage 9:16
        <Seg<Layout> label="Cadrage" value={value.layout} options={(['auto', 'center', 'blur'] as Layout[]).map(l => [l, LAYOUT_LABEL[l]])} onChange={layout => set({ layout })} />
      </div>
      {withInstructions && (
        <label className="field">Consigne pour Claude <span className="field-hint">Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».</span>
          <textarea className="textarea" rows={2} maxLength={1000} value={value.instructions || ''} onChange={e => set({ instructions: e.target.value })} />
        </label>
      )}
      {withInstructions && source && <Ideas source={source} jobId={jobId} onCost={onCost} onPick={instructions => set({ instructions })} />}
    </div>
  )
}

/** Aperçu du style de sous-titres sur une image neutre. */
export function StylePreview({ style }: { style: Style }) {
  return (
    <span className={`pc-style pc-style-${style}`} aria-hidden="true">
      {style === 'sobre' ? <span>On va voir ça ensemble</span>
        : style === 'pop' ? <span>ON <b>VA</b></span>
        : <span>ON <b>VA</b> VOIR</span>}
    </span>
  )
}

/** « ✨ Idées de l'IA » : Claude lit le titre, la description, les chapitres et la miniature, et propose des consignes. */
function Ideas({ source, onPick, jobId, onCost }: { source: Source; onPick: (instruction: string) => void; jobId?: string; onCost?: (c: SuggestCost) => void }) {
  const run = useAdmin()
  const [items, setItems] = useState<{ label: string; instruction: string }[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await run(() => suggest(source, jobId))
      setItems(r.items); setCost(c => c + r.cost.usd); onCost?.(r.cost)
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      <button type="button" className="btn btn-sm pc-ideas-btn" onClick={ask} disabled={busy}>
        {busy ? <><span className="pc-spin pc-spin-sm" aria-hidden="true" />Claude regarde la vidéo…</> : items ? '✨ Autres idées' : '✨ Idées de l’IA pour cette vidéo'}
      </button>
      {err && <span className="small field-err">{err}</span>}
      {cost > 0 && <span className="tiny muted">Idées : {fmtUsd(cost)}</span>}
      {items && (
        <div className="pc-ideas" role="list" aria-label="Idées de consignes">
          {items.map(i => (
            <button key={i.instruction} type="button" role="listitem" className="pc-idea" onClick={() => onPick(i.instruction)} title={i.instruction}>
              <span className="strong small">{i.label}</span><span className="tiny muted">{i.instruction}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Coût de Claude pour un projet (ou au total) : montant, et détail par modèle et par outil. */
export function CostCard({ costs, tools, title = 'Coût IA de ce projet' }: { costs?: CostSummary | null; tools?: Record<string, string>; title?: string }) {
  if (!costs || !costs.calls) return null
  const TOOL: Record<string, string> = { selection: 'Sélection des moments', idees: 'Idées de consignes', ...(tools || {}) }
  return (
    <div className="card col pc-cost" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <span className="strong small">{title}</span>
        <span className="pc-cost-total">{fmtUsd(costs.usd)}</span>
      </div>
      <div className="pc-cost-rows">
        {Object.entries(costs.by_model).map(([m, v]) => (
          <span key={m} className="pc-cost-row"><span>{MODEL_LABEL[m] || m}</span><span className="muted tiny">{v.calls} appel{v.calls > 1 ? 's' : ''} · {Math.round(v.input / 1000)} k + {Math.round(v.output / 1000)} k jetons</span><b>{fmtUsd(v.usd)}</b></span>
        ))}
        {Object.entries(costs.by_tool).map(([k, v]) => (
          <span key={k} className="pc-cost-row muted"><span>{TOOL[k] || k}</span><span className="tiny">{v.calls} appel{v.calls > 1 ? 's' : ''}</span><span>{fmtUsd(v.usd)}</span></span>
        ))}
      </div>
    </div>
  )
}
