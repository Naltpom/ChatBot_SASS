// Clip Maker, studio : panneaux de l'éditeur sans état propre au studio (onglet Texte, onglet Analyse, bandeau des notes,
// carte et feuille « Monter avec l'IA »).
import { useMemo, useState, type Dispatch, type ReactNode, type SetStateAction } from 'react'
import { Icon, Msg, Seg, Sheet } from '../../../ui/ui'
import { errorText } from '../../espace/settings'
import { Pill } from '../../../ui/pill'
import type { Clip, Style } from '../api'
import { SAFE_ZONES, STYLE_LABEL, fmtCount, type Platform9x16 } from '../../../core/apps/clip/jobs/clip.ts'
import {
  HASHTAGS_TIKTOK, IDEAS, PLATFORM, SUB, adviceOf, bestPlatform, durationHint, montageChecks, montageScore, parseHashtags, platformsByFit, scoreToneStrict,
} from '../../../core/apps/clip/editor/clip-editor.ts'

/** Onglet Texte : accroche, titre, légende, hashtags, style et hauteur des sous-titres, zones des applis sur l'aperçu. */
export function TextFields({ clip, editable, subBottom, safe, hits, onSafe, onChange, onSameForAll }: {
  clip: Clip; editable: boolean; subBottom: number; safe: Platform9x16[]; hits: Platform9x16[]
  onSafe: Dispatch<SetStateAction<Platform9x16[]>>; onChange: (patch: Partial<Clip>) => void; onSameForAll: () => void
}) {
  return (
    <fieldset className="col pc-st-fields" style={{ gap: 14 }} disabled={!editable}>
      <label className="field">Accroche <span className="field-hint">À l’écran les 3 premières secondes. Courte : 8 mots au plus.</span>
        <input className="input" maxLength={90} value={clip.hook} onChange={e => onChange({ hook: e.target.value })} />
      </label>
      <label className="field">Titre
        <input className="input" maxLength={120} value={clip.title} onChange={e => onChange({ title: e.target.value })} />
      </label>
      <label className="field">Légende
        <textarea className="textarea" rows={3} maxLength={2200} value={clip.caption} onChange={e => onChange({ caption: e.target.value })} />
      </label>
      <label className="field">Hashtags <span className={`field-hint${clip.hashtags.length > HASHTAGS_TIKTOK ? ' field-err' : ''}`}>{clip.hashtags.length > HASHTAGS_TIKTOK ? 'TikTok en garde 5 au plus.' : '5 au plus pour TikTok.'}</span>
        <input className="input" value={clip.hashtags.join(' ')} placeholder="#astuce #cuisine"
               onChange={e => onChange({ hashtags: parseHashtags(e.target.value) })} />
      </label>
      <div className="field">Sous-titres
        <Seg<Style> label="Style des sous-titres" value={(clip.style || 'karaoke') as Style} options={Object.entries(STYLE_LABEL) as [Style, string][]} onChange={style => onChange({ style })} />
      </div>
      <label className="field">Hauteur des sous-titres <span className="field-hint">{Math.round(subBottom * 100)} % depuis le haut</span>
        <input type="range" min={0.4} max={0.95} step={0.01} value={subBottom} onChange={e => onChange({ sub_bottom: Number(e.target.value) })} />
      </label>
      <div className="col" style={{ gap: 6 }}>
        <span className="pc-label">Zones des applis sur l’aperçu</span>
        <div className="row" style={{ gap: 6 }}>
          {(Object.keys(SAFE_ZONES) as Platform9x16[]).map(p => (
            <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                    onClick={() => onSafe(s => s.includes(p) ? s.filter(x => x !== p) : [...s, p])}>{SAFE_ZONES[p].label}</button>
          ))}
        </div>
        {hits.length > 0 && <Pill tone="warn" dot>Sous-titres sous l’interface {hits.map(p => SAFE_ZONES[p].label).join(', ')}</Pill>}
      </div>
      <button type="button" className="btn btn-sm" style={{ alignSelf: 'flex-start' }}
              onClick={onSameForAll}>
        Même style et hauteur de sous-titres pour tous
      </button>
    </fieldset>
  )
}

/** Carte « Monter ce clip avec l'IA » de l'onglet Montage. */
export function AiCta({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="pc-ai-card pc-ai-cta" onClick={onClick}>
      <span className="pc-ai-ico" aria-hidden="true"><Icon name="star" size={16} /></span>
      <span className="col" style={{ gap: 2, flex: 1, textAlign: 'left' }}>
        <b className="small">Monter ce clip avec l’IA</b>
        <span className="tiny muted">Calques (tête, jeu, élément suivi), effets : prêt à valider. Consigne possible.</span>
      </span>
      <Icon name="right" size={16} />
    </button>
  )
}

export function DurationHint({ seconds }: { seconds: number }) {
  const { label, tone } = durationHint(seconds)
  return <Pill tone={tone}>{label}</Pill>
}

/** Bandeau des notes sous l'aperçu : moment, montage, meilleur réseau et vues estimées. */
export function ScoreStrip({ clip, onOpen }: { clip: Clip; onOpen: () => void }) {
  const mont = montageScore(clip)
  const best = bestPlatform(clip.kpis)
  const views = best && clip.kpis?.views?.[best.id]
  return (
    <button type="button" className="pc-st-scores" onClick={onOpen} aria-label="Voir l’analyse du clip">
      <Score label="Moment" value={clip.score} />
      <Score label="Montage" value={mont} />
      <span className="pc-st-kpi"><span className="tiny muted">Réseau</span><b>{best ? PLATFORM[best.id] : '—'}</b></span>
      <span className="pc-st-kpi"><span className="tiny muted">Vues estimées</span><b>{views ? `~${fmtCount(views.mid)}` : '—'}</b></span>
    </button>
  )
}

function Score({ label, value }: { label: string; value: number | null | undefined }) {
  const tone = scoreToneStrict(value)
  return (
    <span className="pc-st-kpi">
      <span className="tiny muted">{label}</span>
      <b className={`pc-score-${tone}`}>{value == null ? '—' : value}</b>
    </span>
  )
}

/** Onglet Analyse : notes détaillées du moment et du montage, réseaux, vues estimées, conseils. */
export function Analysis({ clip }: { clip: Clip }) {
  const sc = clip.scores || {}
  const subs = SUB.filter(([k]) => typeof sc[k] === 'number')
  const k = clip.kpis
  const m = clip.montage_kpi
  const uniq = adviceOf(clip)
  return (
    <div className="col" style={{ gap: 16 }}>
      <AnalysisBlock title="Moment" score={clip.score} hint={sc.estimated ? 'Estimé sans IA (pics d’audience, débit, questions).' : undefined}>
        {subs.length > 0
          ? <div className="pc-bars">{subs.map(([key, label, help]) => <Bar key={key} label={label} help={help} value={sc[key] as number} />)}</div>
          : <span className="tiny muted">Notes détaillées : disponibles sur les nouveaux projets.</span>}
        {(sc.why || clip.reason) && <p className="small">{sc.why || clip.reason}</p>}
      </AnalysisBlock>
      <AnalysisBlock title="Montage" score={montageScore(clip)}>
        {m?.details
          ? <ul className="pc-checks">{montageChecks(m).map(([key, c]) => (
              <li key={key} className={`pc-check ${c.ok ? 'ok' : 'ko'}`}>
                <span className="pc-check-ico" aria-hidden="true">{c.ok ? '✓' : '!'}</span>
                <span className="small">{c.note}</span>
                <span className="tiny muted pc-check-pts">{Math.round(c.points)}/{c.max}</span>
              </li>
            ))}</ul>
          : <span className="tiny muted">Le montage est noté à la création du projet et après chaque retouche.</span>}
      </AnalysisBlock>
      {k?.platforms && k.platforms.length > 0 && (
        <section className="col" style={{ gap: 8 }}>
          <span className="pc-label">Réseaux et vues estimées</span>
          {platformsByFit(k).map(p => {
            const v = k.views?.[p.id]
            return (
              <div key={p.id} className="pc-plat">
                <span className="pc-plat-name strong small">{PLATFORM[p.id]}</span>
                <span className="pc-bar"><i style={{ width: `${p.fit}%` }} /></span>
                <span className="small pc-plat-v">{v ? `${fmtCount(v.low)} – ${fmtCount(v.high)}` : '—'}</span>
                {(p.why || k.duration_ok?.[p.id]) && <span className="tiny muted pc-plat-why">{[p.why, k.duration_ok?.[p.id]?.note].filter(Boolean).join(' · ')}</span>}
              </div>
            )
          })}
          {k.basis && <span className="tiny muted">{k.basis}</span>}
          {k.confidence && <span className="row-nw" style={{ gap: 6 }}><span className="tiny muted">Fiabilité de l’estimation</span><Pill tone={k.confidence === 'bonne' ? 'ok' : k.confidence === 'moyenne' ? 'warn' : 'muted'}>{k.confidence}</Pill></span>}
        </section>
      )}
      {uniq.length > 0 && (
        <section className="col" style={{ gap: 6 }}>
          <span className="pc-label">Conseils</span>
          <ul className="pc-advice">{uniq.map((a, i) => <li key={i} className="small">{a}</li>)}</ul>
        </section>
      )}
    </div>
  )
}

function AnalysisBlock({ title, score, hint, children }: { title: string; score: number | null | undefined; hint?: string; children: ReactNode }) {
  const tone = scoreToneStrict(score)
  return (
    <section className="pc-an card col" style={{ gap: 8 }}>
      <div className="row-nw" style={{ justifyContent: 'space-between' }}>
        <span className="strong">{title}</span>
        <span className={`pc-an-score pc-score-${tone}`}>{score == null ? '—' : score}<small>/100</small></span>
      </div>
      {hint && <span className="tiny muted">{hint}</span>}
      {children}
    </section>
  )
}

function Bar({ label, help, value }: { label: string; help: string; value: number }) {
  const tone = scoreToneStrict(value)
  return (
    <div className="pc-barrow" title={help}>
      <span className="small">{label}</span>
      <span className={`pc-bar ${tone}`}><i style={{ width: `${Math.max(2, Math.min(100, value))}%` }} /></span>
      <b className="small">{value}</b>
    </div>
  )
}

/** Montage par l'IA d'un clip, avec une consigne facultative. */
export function AiSheet({ clip, onClose, onRun }: { clip: Clip; onClose: () => void; onRun: (instructions: string) => Promise<void> }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async () => {
    setBusy(true); setErr('')
    try { await onRun(text) } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  const ideas = useMemo(() => IDEAS, [])
  return (
    <Sheet title="Monter ce clip avec l’IA" onClose={onClose} className="pc-sheet">
      <div className="col" style={{ gap: 12 }}>
        <span className="small muted">Claude regarde 5 images de « {clip.title || 'ce moment'} », repère visages et éléments, et place les calques. Le montage actuel est remplacé ; vous pourrez tout retoucher.</span>
        <label className="field">Consigne (facultatif)
          <textarea className="textarea" rows={3} maxLength={800} value={text} placeholder="Ex. : mets la moto en incrustation quand elle passe" onChange={e => setText(e.target.value)} />
        </label>
        <div className="pc-ideas">
          {ideas.map(i => <button key={i} type="button" className="pc-idea small" onClick={() => setText(i)}>{i}</button>)}
        </div>
        {err && <Msg kind="err">{err}</Msg>}
        <button type="button" className="btn btn-primary btn-block btn-lg" disabled={busy} onClick={go}>
          <Icon name="star" />{busy ? 'Claude regarde le moment…' : 'Monter le clip'}
        </button>
      </div>
    </Sheet>
  )
}
