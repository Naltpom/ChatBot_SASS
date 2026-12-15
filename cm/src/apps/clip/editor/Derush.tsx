// Clip Maker : dérush d'un clip dans l'onglet Moment du studio (rythme, réglages fins, calcul des coupes par le serveur,
// frise et liste des coupes à activer ou non, propositions hors sujet à accepter ou refuser, durée finale), et choix du
// dérush au lancement d'un projet et dans les réglages.
import { useState } from 'react'
import { Msg, Seg } from '../../../ui/ui'
import { errorText, useAdmin } from '../../espace/settings'
import { Pill } from '../../../ui/pill'
import { t } from '../../../lib/i18n'
import * as api from '../api'
import type { Clip, Cut, DerushChoice, DerushResult, DerushRhythm } from '../api'
import { fmtTime, fmtUsd } from '../../../core/apps/clip/jobs/clip.ts'
import {
  AI_NOTE, BREATH_RANGE, CUT_KIND_LABEL, DERUSH_CHOICES, DERUSH_HINT, RHYTHM_LABEL, SETTING_LABEL, SILENCE_RANGE, TOO_SHORT, changeSetting, cutGroups,
  derushBody, derushPreset, derushValues, dropCut, finalDuration, fmtSec, isDerushOn, offTopicProposals, setCutActive, tooShortAfterCuts,
  type DerushValues,
} from '../../../core/apps/clip/editor/clip-derush.ts'

type Patch = Pick<Clip, 'derush' | 'cuts'>
const SWITCHES = ['fillers', 'false_starts', 'off_topic', 'keep_reactions'] as const
const boundsKey = (c: Pick<Clip, 'start' | 'end' | 'derush'>) => JSON.stringify([c.start, c.end, c.derush])

/** Choix « Dérush des clips » du lancement et des réglages par défaut. */
export function DerushChoiceField({ value, onChange }: { value: DerushChoice | undefined; onChange: (v: DerushChoice) => void }) {
  const v = value || 'none'
  return (
    <div className="field">{t('Dérush des clips')}
      <Seg<DerushChoice> label={t('Dérush des clips')} value={v} options={DERUSH_CHOICES.map(([k, l]) => [k, t(l)])} onChange={onChange} />
      <span className="field-hint">{t('Coupe les silences et les hésitations dans chaque clip.')} {t(DERUSH_HINT[v])}</span>
    </div>
  )
}

/** Section Dérush de l'onglet Moment. Rien n'est enregistré par le calcul : les coupes partent avec le brouillon. */
export function DerushPanel({ jobId, clip, editable, t, onChange, onSeek }: {
  jobId: string; clip: Clip; editable: boolean; t: number; onChange: (p: Patch) => void; onSeek: (t: number) => void
}) {
  const run = useAdmin()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [result, setResult] = useState<{ clip: string; notice: string | null; ai: DerushResult['ai']; usd: number | null } | null>(null)
  const [computed, setComputed] = useState<Record<string, string>>({})
  const rhythm: DerushRhythm = clip.derush?.rhythm || 'none'
  const on = isDerushOn(clip)
  const cuts = clip.cuts || []
  const len = clip.end - clip.start
  const stale = on && cuts.length > 0 && clip.id in computed && computed[clip.id] !== boundsKey(clip)
  const shown = result?.clip === clip.id ? result : null
  const ai = shown ? AI_NOTE[shown.ai] : null
  // Coupes venues du serveur : leur réglage de départ est noté au premier changement, pour signaler qu'elles sont à refaire.
  const changeDerush = (p: Patch) => {
    if (cuts.length && !(clip.id in computed)) setComputed(m => ({ ...m, [clip.id]: boundsKey(clip) }))
    onChange(p)
  }

  const compute = async () => {
    const d = clip.derush
    if (!d || !on) return
    setBusy(true); setErr('')
    try {
      const r = await run(() => api.derush(jobId, derushBody(clip, d)))
      onChange({ derush: r.derush, cuts: r.cuts })
      setComputed(m => ({ ...m, [clip.id]: boundsKey({ ...clip, derush: r.derush }) }))
      setResult({ clip: clip.id, notice: r.notice, ai: r.ai, usd: r.cost?.usd ?? null })
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }

  return (
    <fieldset className="pc-derush" disabled={!editable} aria-labelledby="pc-derush-title">
      <div className="pc-derush-head">
        <span id="pc-derush-title" className="pc-label">Dérush</span>
        {on && cuts.length > 0 && <span className="small">{fmtSec(len)} → <b>{fmtSec(finalDuration(clip))}</b></span>}
      </div>
      <Seg<DerushRhythm> label="Rythme du dérush" value={rhythm} onChange={r => r !== 'custom' && changeDerush({ derush: derushPreset(r) })}
                         options={[...DERUSH_CHOICES, ...(rhythm === 'custom' ? [['custom', RHYTHM_LABEL.custom] as [DerushRhythm, string]] : [])]} />
      <span className="field-hint">{rhythm === 'custom' ? 'Réglages choisis à la main.' : DERUSH_HINT[rhythm]}</span>
      <FineSettings clip={clip} on={on} onChange={changeDerush} />
      <button type="button" className="btn btn-sm pc-derush-go" disabled={!on || busy} onClick={compute}>
        {busy ? <><span className="pc-spin pc-spin-sm" aria-hidden="true" />Calcul des coupes…</> : cuts.length ? 'Recalculer les coupes' : 'Calculer les coupes'}
      </button>
      {stale && <span className="tiny status-warn">Réglages ou bornes changés : recalculez les coupes.</span>}
      {err && <Msg kind="err">{err}</Msg>}
      {shown?.notice && <Msg kind="info">{shown.notice}</Msg>}
      {ai && <span className={`tiny ${ai.tone === 'info' ? '' : 'muted'}`}>{ai.text}</span>}
      {shown?.usd != null && <span className="tiny muted">Dérush : {fmtUsd(shown.usd)}</span>}
      {on && tooShortAfterCuts(clip) && <span className="tiny field-err">{TOO_SHORT}</span>}
      {cuts.length > 0 && <CutStrip clip={clip} on={on} t={t} onToggle={i => onChange({ cuts: setCutActive(cuts, i, !cuts[i].active) })} />}
      {!on && cuts.length > 0 && <span className="tiny muted">Rythme « Aucun » : les coupes sont gardées mais pas appliquées.</span>}
      <Proposals cuts={cuts} onSeek={onSeek} onChange={next => onChange({ cuts: next })} />
      <CutList cuts={cuts} onSeek={onSeek} onChange={next => onChange({ cuts: next })} />
    </fieldset>
  )
}

/** Les six réglages du rythme ; en changer un donne « Personnalisé », sauf retour sur une ligne de la table. */
function FineSettings({ clip, on, onChange }: { clip: Clip; on: boolean; onChange: (p: Patch) => void }) {
  const values = derushValues(clip.derush)
  const setValue = (patch: Partial<DerushValues>) => onChange({ derush: changeSetting(clip.derush, patch) })
  return (
    <details className="pc-derush-fine">
      <summary className="small">Réglages fins</summary>
      <label className="field">{SETTING_LABEL.silence_min} <span className="field-hint">{fmtSec(values.silence_min)}</span>
        <input type="range" min={SILENCE_RANGE[0]} max={SILENCE_RANGE[1]} step={0.05} value={values.silence_min} disabled={!on}
               onChange={e => setValue({ silence_min: Number(e.target.value) })} />
      </label>
      <label className="field">{SETTING_LABEL.breath} <span className="field-hint">{fmtSec(values.breath)}</span>
        <input type="range" min={BREATH_RANGE[0]} max={BREATH_RANGE[1]} step={0.05} value={values.breath} disabled={!on}
               onChange={e => setValue({ breath: Number(e.target.value) })} />
      </label>
      {SWITCHES.map(k => (
        <label key={k} className="check">
          <input type="checkbox" checked={values[k]} disabled={!on} onChange={e => setValue({ [k]: e.target.checked })} />
          <span className="small">{SETTING_LABEL[k]}</span>
        </label>
      ))}
    </details>
  )
}

/** Frise du moment : une marque par coupe (toucher l'active ou la désactive), tête de lecture. */
function CutStrip({ clip, on, t, onToggle }: { clip: Clip; on: boolean; t: number; onToggle: (index: number) => void }) {
  const len = clip.end - clip.start || 1
  const pct = (v: number) => `${((Math.min(Math.max(v, clip.start), clip.end) - clip.start) / len) * 100}%`
  const width = (c: Cut) => `${(Math.max(0, Math.min(c.end, clip.end) - Math.max(c.start, clip.start)) / len) * 100}%`
  return (
    <div className="pc-derush-strip" role="group" aria-label="Coupes sur le moment">
      {(clip.cuts || []).map((c, i) => (
        <button key={i} type="button" className={`pc-derush-cut${c.active && on ? ' on' : ''}${c.kind === 'off_topic' && !c.active ? ' prop' : ''}`}
                style={{ left: pct(c.start), width: width(c) }} onClick={() => onToggle(i)}
                aria-pressed={c.active} title={`${c.reason || CUT_KIND_LABEL[c.kind]} (${fmtTime(c.start, true)} → ${fmtTime(c.end, true)})`}>
          <span className="pc-hidden">{c.reason || CUT_KIND_LABEL[c.kind]}</span>
        </button>
      ))}
      {t >= clip.start && t <= clip.end && <span className="pc-tl-head" style={{ left: pct(t) }} />}
    </div>
  )
}

/** Propositions « hors sujet » de l'IA : jamais appliquées sans acceptation. */
function Proposals({ cuts, onSeek, onChange }: { cuts: Cut[]; onSeek: (t: number) => void; onChange: (cuts: Cut[]) => void }) {
  const rows = offTopicProposals(cuts)
  if (!rows.length) return null
  return (
    <section className="col" style={{ gap: 6 }} aria-label="Hors sujet proposé par l’IA">
      <span className="small strong">Hors sujet proposé par l’IA</span>
      <ul className="pc-cuts">
        {rows.map(({ cut, index }) => (
          <li key={index} className="pc-cut-prop">
            <button type="button" className="linkbtn small pc-cut-time" onClick={() => onSeek(cut.start)}>{fmtTime(cut.start, true)} · {fmtSec(cut.end - cut.start)}</button>
            <span className="tiny pc-cut-reason">{cut.reason}</span>
            <span className="row-nw" style={{ gap: 6 }}>
              <button type="button" className="btn btn-sm btn-primary" onClick={() => onChange(setCutActive(cuts, index, true))}>Accepter</button>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => onChange(dropCut(cuts, index))}>Refuser</button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Coupes par sorte, chacune activable ; durée coupée par sorte. */
function CutList({ cuts, onSeek, onChange }: { cuts: Cut[]; onSeek: (t: number) => void; onChange: (cuts: Cut[]) => void }) {
  const groups = cutGroups(cuts)
  if (!groups.length) return null
  return (
    <div className="col" style={{ gap: 6 }}>
      {groups.map(g => (
        <details key={g.kind} className="pc-cut-group">
          <summary className="small"><b>{g.label}</b><Pill tone="muted">{g.rows.length}</Pill><span className="tiny muted">−{fmtSec(g.seconds)}</span></summary>
          <ul className="pc-cuts">
            {g.rows.map(({ cut, index }) => (
              <li key={index} className="pc-cut-row">
                <input type="checkbox" checked={cut.active} aria-label={`Couper : ${cut.reason || g.label}`}
                       onChange={e => onChange(setCutActive(cuts, index, e.target.checked))} />
                <button type="button" className="linkbtn small pc-cut-time" onClick={() => onSeek(cut.start)}>{fmtTime(cut.start, true)} · {fmtSec(cut.end - cut.start)}</button>
                <span className="tiny muted pc-cut-reason">{cut.reason}</span>
              </li>
            ))}
          </ul>
        </details>
      ))}
    </div>
  )
}
