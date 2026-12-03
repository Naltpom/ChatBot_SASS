// Proto Cut : pièces partagées par l'accueil et la page d'un projet (courbe d'audience, réglages d'un découpage,
// fiche d'une vidéo, rafraîchissement).
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { giveToComposer } from '../composer/handoff'
import { Icon, Seg } from '../components/ui'
import { Pill, errorText, useAdmin } from '../pages/admin/shared'
import { fileUrl, suggest, type Clip, type CostSummary, type Layout, type Options, type Source, type Style, type SuggestCost } from './api'
import { DURATIONS, LAYOUT_LABEL, MODEL_LABEL, SAFE_ZONES, STYLE_LABEL, autoClips, captionHits, fmtUsd, type Platform9x16, durationIndex, fmtCount, fmtTime, heatmapPath, isFreeLicense, licenseLabel, postText } from './logic'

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
      {withInstructions && (
        <div className="col" style={{ gap: 8 }}>
          <span className="pc-label">Ce que fait l’IA</span>
          <div className="pc-modes" role="radiogroup" aria-label="Ce que fait l’IA">
            {([['ai', 'Clips + montage', 'Chaque clip arrive monté (calques, tête, élément suivi), noté et prêt à valider.'],
               ['simple', 'Clips seulement', 'Les meilleurs moments, cadrés simplement ; montage par l’IA à la demande, clip par clip.']] as const).map(([k, title, text]) => (
              <button key={k} type="button" role="radio" aria-checked={(value.montage || 'ai') === k} className="pc-mode" onClick={() => set({ montage: k })}>
                <b className="small">{title}</b><span className="tiny muted">{text}</span>
              </button>
            ))}
          </div>
          {(value.montage || 'ai') === 'ai' && (
            <label className="field">Consigne de montage <span className="field-hint">Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».</span>
              <input className="input" maxLength={800} value={value.montage_instructions || ''} onChange={e => set({ montage_instructions: e.target.value })} />
            </label>
          )}
        </div>
      )}
      <label className="row-nw" style={{ gap: 10 }}>
        <input type="checkbox" role="switch" className="nt-switch" checked={value.review ?? true} onChange={e => set({ review: e.target.checked })} />
        <span className="small"><b>Je valide les moments avant le rendu</b><br /><span className="muted">{value.review ?? true
          ? 'Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.'
          : 'Tout automatique : les clips sont rendus directement.'}</span></span>
      </label>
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

/** Emplacement des sous-titres et de l'accroche sur une image 9:16, avec les zones recouvertes par TikTok, Reels, Shorts. */
export function PlacementFrame({ value, onChange }: {
  value: { sub_bottom: number; sub_side: number; hook_top: number }
  onChange: (v: { sub_bottom: number; sub_side: number; hook_top: number }) => void
}) {
  const [safe, setSafe] = useState<Platform9x16[]>(['tiktok', 'reels', 'shorts'])
  const [v, setV] = useState(value)
  useEffect(() => setV(value), [value.sub_bottom, value.sub_side, value.hook_top]) // eslint-disable-line react-hooks/exhaustive-deps
  const hits = safe.filter(p => captionHits(v.sub_bottom, v.sub_side, p))
  const commit = (next: typeof v) => { setV(next); onChange(next) }
  return (
    <div className="pc-place">
      <div className="pc-ed-preview pc-place-frame">
        <span className="pc-place-bg" aria-hidden="true" />
        <span className="pc-ed-hook" style={{ top: `${v.hook_top * 100}%` }}>Accroche du clip</span>
        <span className="pc-ed-cap pc-style-karaoke" style={{ bottom: `${(1 - v.sub_bottom) * 100}%`, left: `${v.sub_side * 100}%`, right: `${v.sub_side * 100}%` }}>
          <span>ON </span><span className="on">VA </span><span>VOIR ÇA</span>
        </span>
        {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
          <span key={`${p}${i}`} className={`pc-safe pc-safe-${p}`} style={{ left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` }} />
        )))}
      </div>
      <div className="col" style={{ gap: 10, minWidth: 0 }}>
        <div className="row" style={{ gap: 6 }}>
          {(Object.keys(SAFE_ZONES) as Platform9x16[]).map(p => (
            <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                    onClick={() => setSafe(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])}>Zones {SAFE_ZONES[p].label}</button>
          ))}
        </div>
        {hits.length > 0
          ? <Pill tone="warn" dot>Les sous-titres passent sous l’interface de {hits.map(p => SAFE_ZONES[p].label).join(', ')}</Pill>
          : <Pill tone="ok" dot>Sous-titres hors des zones cochées</Pill>}
        <label className="field">Bas des sous-titres <span className="field-hint">{Math.round(v.sub_bottom * 100)} % depuis le haut</span>
          <input type="range" min={0.4} max={0.95} step={0.01} value={v.sub_bottom} onChange={e => setV({ ...v, sub_bottom: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <label className="field">Marges gauche et droite <span className="field-hint">{Math.round(v.sub_side * 100)} % de chaque côté</span>
          <input type="range" min={0} max={0.3} step={0.01} value={v.sub_side} onChange={e => setV({ ...v, sub_side: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <label className="field">Haut de l’accroche <span className="field-hint">{Math.round(v.hook_top * 100)} % depuis le haut</span>
          <input type="range" min={0} max={0.6} step={0.01} value={v.hook_top} onChange={e => setV({ ...v, hook_top: Number(e.target.value) })} onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
        </label>
        <span className="tiny muted">Zones approximatives (les applis les changent de temps en temps). Réglable aussi clip par clip dans l’éditeur.</span>
      </div>
    </div>
  )
}

/** Ouvre le clip créé dans « Nouvelle publication » (comptes et heure choisis là-bas). */
export function ScheduleButton({ job, clip, disabled }: { job: { id: string }; clip: Clip; disabled: boolean }) {
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try {
      const r = await fetch(fileUrl(job.id, clip.id, 'clip.mp4', clip.rendered_at), { credentials: 'same-origin' })
      if (!r.ok) throw new Error(`Clip indisponible (${r.status})`)
      const name = `${(clip.title || 'clip').replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '').toLowerCase() || 'clip'}.mp4`
      giveToComposer({ file: new File([await r.blob()], name, { type: 'video/mp4' }), title: clip.title || 'Clip',
                       caption: postText(clip.caption || '', clip.hashtags || []) })
      nav('/nouvelle?depuis=proto-cut')
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }
  return (
    <>
      <button type="button" className="btn btn-sm" disabled={disabled || busy} onClick={go} title="Ouvrir dans « Nouvelle publication » pour choisir les comptes et l’heure">
        <Icon name="calendar" size={16} />{busy ? 'Préparation…' : 'Programmer'}
      </button>
      {err && <span className="tiny field-err">{err}</span>}
    </>
  )
}
