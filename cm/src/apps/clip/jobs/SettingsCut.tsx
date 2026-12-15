// Clip Maker → Réglages, « Découpage » : réglages par défaut d'un découpage, emplacement des sous-titres et de
// l'accroche sur une image 9:16, transcription.
import { useState } from 'react'
import { t } from '../../../lib/i18n'
import { useChanged } from '../../../lib/hooks'
import { SAFE_ZONES, captionHits, type Platform9x16 } from '../../../core/apps/clip/jobs/clip.ts'
import { WHISPER_LABEL, optionsOf } from '../../../core/apps/clip/jobs/clip-jobs.ts'
import { WHISPER_LANGS } from '../../../core/apps/clip/jobs/clip-settings.ts'
import { SaveNote, SettingsCard, type Notice, type SectionProps } from './home-parts'
import { OptionsForm } from './Options'

export function DefaultsSection({ s, save, note }: SectionProps) {
  return (
    <SettingsCard id="defaults" title={t('Découpage par défaut')} lead={t('Valeurs proposées à chaque nouveau projet ; modifiables au lancement.')}>
      <OptionsForm value={optionsOf(s)} withInstructions={false}
                   onChange={o => save({ review: o.review, clips: o.clips, min_sec: o.min_sec, max_sec: o.max_sec, style: o.style, layout: o.layout, derush: o.derush }, 'defaults')} />
      <SaveNote note={note('defaults')} />
    </SettingsCard>
  )
}

export function PlacementSection({ s, save, note }: SectionProps) {
  return (
    <SettingsCard id="placement" title={t('Emplacement des sous-titres')}>
      <PlacementFrame value={{ sub_bottom: s.sub_bottom, sub_side: s.sub_side, hook_top: s.hook_top }} note={note('placement')}
                      onChange={p => save(p, 'placement')} />
    </SettingsCard>
  )
}

type Placement = { sub_bottom: number; sub_side: number; hook_top: number }
const PLATFORMS = Object.keys(SAFE_ZONES) as Platform9x16[]

/** Emplacement des sous-titres et de l'accroche sur une image 9:16, avec les zones recouvertes par TikTok, Reels, Shorts.
 *  Enregistré au relâchement du curseur, pas à chaque pas. */
function PlacementFrame({ value, onChange, note }: { value: Placement; onChange: (v: Placement) => void; note?: Notice }) {
  const [safe, setSafe] = useState<Platform9x16[]>(PLATFORMS)
  const [v, setV] = useState(value)
  const valueChanged = useChanged(value.sub_bottom, value.sub_side, value.hook_top)
  if (valueChanged) setV(value)
  const hits = safe.filter(p => captionHits(v.sub_bottom, v.sub_side, p))
  const commit = (next: Placement) => { setV(next); onChange(next) }
  const slider = (key: keyof Placement, label: string, hint: string, min: number, max: number) => (
    <label className="field">{label} <span className="field-hint">{hint}</span>
      <input type="range" min={min} max={max} step={0.01} value={v[key]} onChange={e => setV({ ...v, [key]: Number(e.target.value) })}
             onPointerUp={() => commit(v)} onKeyUp={() => commit(v)} />
    </label>
  )
  return (
    <div className="pc-place">
      <div className="pc-ed-preview pc-place-frame">
        <span className="pc-place-bg" aria-hidden="true" />
        <span className="pc-ed-hook" style={{ top: `${v.hook_top * 100}%` }}>{t('Accroche du clip')}</span>
        <span className="pc-ed-cap pc-style-karaoke" style={{ bottom: `${(1 - v.sub_bottom) * 100}%`, left: `${v.sub_side * 100}%`, right: `${v.sub_side * 100}%` }}>
          <span>ON </span><span className="on">VA </span><span>VOIR ÇA</span>
        </span>
        {safe.map(p => SAFE_ZONES[p].zones.map((z, i) => (
          <span key={`${p}${i}`} className={`pc-safe pc-safe-${p}`} style={{ left: `${z.x * 100}%`, top: `${z.y * 100}%`, width: `${z.w * 100}%`, height: `${z.h * 100}%` }} />
        )))}
      </div>
      <div className="col" style={{ gap: 12, minWidth: 0 }}>
        <div className="pc-chips" role="group" aria-label={t('Zones affichées')}>
          {PLATFORMS.map(p => (
            <button key={p} type="button" className="chip" aria-pressed={safe.includes(p)}
                    onClick={() => setSafe(x => x.includes(p) ? x.filter(y => y !== p) : [...x, p])}>{t('Zones {app}', { app: SAFE_ZONES[p].label })}</button>
          ))}
        </div>
        <p className={`small pc-place-state ${hits.length ? 'status-warn' : 'status-ok'}`} role="status">
          {hits.length
            ? t('Les sous-titres passent sous l’interface de {apps}.', { apps: hits.map(p => SAFE_ZONES[p].label).join(', ') })
            : t('Sous-titres hors des zones affichées.')}
        </p>
        {slider('sub_bottom', t('Bas des sous-titres'), t('{n} % depuis le haut', { n: Math.round(v.sub_bottom * 100) }), 0.4, 0.95)}
        {slider('sub_side', t('Marges gauche et droite'), t('{n} % de chaque côté', { n: Math.round(v.sub_side * 100) }), 0, 0.3)}
        {slider('hook_top', t('Haut de l’accroche'), t('{n} % depuis le haut', { n: Math.round(v.hook_top * 100) }), 0, 0.6)}
        <SaveNote note={note} />
        <span className="tiny muted">{t('Zones approximatives : les applis les changent de temps en temps. Réglable aussi clip par clip dans l’éditeur.')}</span>
      </div>
    </div>
  )
}

export function WhisperSection({ s, save, note }: SectionProps) {
  return (
    <SettingsCard id="whisper" title={t('Transcription')} lead={t('Whisper écrit ce qui se dit dans la vidéo, mot à mot et minuté.')}>
      <label className="field">{t('Modèle')} <span className="field-hint">{t('Sur le processeur du serveur : « base » transcrit environ 15 fois plus vite que le temps réel, « small » environ 4 fois.')}</span>
        <select className="select" value={s.whisper_model} onChange={e => save({ whisper_model: e.target.value }, 'whisper_model')}>
          {s.whisper_models.map(m => <option key={m} value={m}>{WHISPER_LABEL[m] ? t(WHISPER_LABEL[m]) : m}</option>)}
        </select>
        <SaveNote note={note('whisper_model')} />
      </label>
      <label className="field">{t('Langue')}
        <select className="select" value={s.language} onChange={e => save({ language: e.target.value }, 'language')}>
          {WHISPER_LANGS.map(([k, label]) => <option key={k} value={k}>{t(label)}</option>)}
        </select>
        <SaveNote note={note('language')} />
      </label>
      <label className="field">{t('Durée maximale d’une vidéo (minutes)')}
        <input className="input" type="number" min={1} max={240} defaultValue={s.max_source_min}
               onBlur={e => { const v = Number(e.target.value); if (v && v !== s.max_source_min) save({ max_source_min: v }, 'max_source_min') }} />
        <SaveNote note={note('max_source_min')} />
      </label>
    </SettingsCard>
  )
}
