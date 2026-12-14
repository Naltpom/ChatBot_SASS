// Clip Maker : réglages d'un découpage. Au lancement : ce que fait l'IA, validation des moments, consigne et idées de
// Claude, puis sections repliables avec leur résumé (réglages des clips, programmation automatique, avancé). Dans les
// réglages par défaut : les champs à plat, sans consignes.
import { useId, type ReactNode } from 'react'
import { Seg } from '../components/ui'
import { t } from '../i18n/index.ts'
import {
  DURATIONS, LAUNCH_LAYOUTS, LAYOUT_LABEL, STYLE_LABEL, autoClips, durationIndex, fmtTime,
  type Layout, type Options, type Source, type Style, type SuggestCost,
} from '../core/apps/clip/jobs/clip.ts'
import { NO_KEY, launchMode } from '../core/apps/clip/jobs/clip-jobs.ts'
import { autoScheduleSummary, clipSettingsSummary } from '../core/apps/clip/jobs/clip-home.ts'
import { AutoScheduleBox, type AutoState } from '../clip/AutoSchedule'
import { DerushChoiceField } from '../clip/Derush'
import { Fold, joinPhrases } from './home-parts'
import { CLIP_COUNTS } from './home-texts'
import { Ideas } from '../clip/Ideas'

export function OptionsForm({ value, onChange, withInstructions = true, hasKey = true, auto, duration, source, jobId, onCost, advanced }: {
  value: Options; onChange: (o: Options) => void; withInstructions?: boolean; duration?: number | null
  /** Sans clé Anthropic, « Clips + montage » et la programmation automatique sont indisponibles. */
  hasKey?: boolean
  auto?: AutoState
  /** Fiche de la vidéo : idées de Claude pour la consigne. */
  source?: Source | null
  /** Projet déjà créé (« Nouvelle sélection ») : le coût des idées lui est rattaché. */
  jobId?: string
  onCost?: (c: SuggestCost) => void
  /** Section « Avancé » de la feuille (modèle, fichier de la vidéo), avec son résumé. */
  advanced?: { summary: string; content: ReactNode }
}) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const mode = launchMode(value, hasKey)
  if (!withInstructions) {
    return (
      <div className="col" style={{ gap: 16 }}>
        <ReviewSwitch value={value} set={set} />
        <DerushChoiceField value={value.derush} onChange={derush => set({ derush })} />
        <ClipFields value={value} set={set} duration={duration} />
      </div>
    )
  }
  const byAi = mode === 'ai'
  const showAuto = !!auto && (byAi || !hasKey)
  const autoProblem = auto?.problems[0]
  return (
    <div className="col" style={{ gap: 16 }}>
      <ModeChoice mode={mode} hasKey={hasKey} onPick={montage => set({ montage })} />
      <ReviewSwitch value={value} set={set} />
      <div className="pc-launch-card">
        {hasKey && (
          <div className="pc-instr">
            <label className="field">{t('Consigne pour Claude')} <span className="field-hint">{t('Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».')}</span>
              <textarea className="textarea" rows={2} maxLength={1000} value={value.instructions || ''} onChange={e => set({ instructions: e.target.value })} />
            </label>
            {source && <Ideas source={source} jobId={jobId} onCost={onCost} onPick={instructions => set({ instructions })} />}
          </div>
        )}
        <Fold icon="settings" title={t('Réglages des clips')} summary={joinPhrases(clipSettingsSummary(value, byAi))}>
          {byAi && (
            <label className="field">{t('Consigne de montage')} <span className="field-hint">{t('Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».')}</span>
              <input className="input" maxLength={800} value={value.montage_instructions || ''} onChange={e => set({ montage_instructions: e.target.value })} />
            </label>
          )}
          <DerushChoiceField value={value.derush} onChange={derush => set({ derush })} />
          {byAi ? <AiPicked /> : <ClipFields value={value} set={set} duration={duration} />}
        </Fold>
        {showAuto && auto && (
          <Fold icon="calendar" title={t('Programmer automatiquement')} alert={autoProblem ? t(autoProblem) : undefined}
                summary={joinPhrases(autoScheduleSummary({ hasKey, on: auto.prefs.on, accounts: auto.chosen.length, perDay: auto.prefs.perDay, from: auto.prefs.from, to: auto.prefs.to }))}>
            <AutoScheduleBox a={auto} hasKey={hasKey} license={source?.license} />
          </Fold>
        )}
        {advanced && <Fold icon="layers" title={t('Avancé')} summary={advanced.summary}>{advanced.content}</Fold>}
      </div>
    </div>
  )
}

/** « Ce que fait l'IA » : deux cartes à choix unique. */
function ModeChoice({ mode, hasKey, onPick }: { mode: 'ai' | 'simple'; hasKey: boolean; onPick: (m: 'ai' | 'simple') => void }) {
  const name = useId()
  const choices = [
    ['ai', t('Clips + montage'), t('L’IA choisit les moments, coupe, sous-titre, cadre et relit le rendu.')],
    ['simple', t('Clips seulement'), t('Vous réglez nombre, durée, sous-titres et cadrage ; montage par l’IA à la demande.')],
  ] as const
  return (
    <fieldset className="pc-modes">
      <legend className="pc-label">{t('Ce que fait l’IA')}</legend>
      {choices.map(([k, title, text]) => (
        <label key={k} className="pc-mode" data-on={mode === k || undefined} data-off={(k === 'ai' && !hasKey) || undefined}>
          <span className="pc-mode-title"><input type="radio" name={name} checked={mode === k} disabled={k === 'ai' && !hasKey} onChange={() => onPick(k)} />{title}</span>
          <span className="small muted">{text}</span>
        </label>
      ))}
      {!hasKey && <span className="tiny muted pc-modes-note">{t(NO_KEY)}</span>}
    </fieldset>
  )
}

function ReviewSwitch({ value, set }: { value: Options; set: (p: Partial<Options>) => void }) {
  const on = value.review ?? true
  return (
    <label className="pc-switch-row pc-switch-card">
      <span className="grow"><b>{t('Je valide les moments avant le rendu')}</b><span className="small muted">{on
        ? t('Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.')
        : t('Tout automatique : les clips sont rendus directement.')}</span></span>
      <input type="checkbox" role="switch" className="nt-switch" checked={on} onChange={e => set({ review: e.target.checked })} />
    </label>
  )
}

/** « Clips + montage » : ces réglages sont décidés par l'IA, clip par clip. */
function AiPicked() {
  return (
    <p className="pc-ai-picks small">
      {t('Nombre de clips, durée, sous-titres et cadrage 9:16 : choisis par l’IA pour chaque clip, d’après ce qui est affiché (texte incrusté, score, visages…), puis relus sur le rendu. Vos consignes priment.')}
    </p>
  )
}

function ClipFields({ value, set, duration }: { value: Options; set: (p: Partial<Options>) => void; duration?: number | null }) {
  const di = durationIndex(value.min_sec, value.max_sec)
  const n = duration ? autoClips(duration, value.min_sec) : 0
  return (
    <>
      <div className="field">{t('Nombre de clips')}
        <Seg label={t('Nombre de clips')} value={value.clips} options={CLIP_COUNTS.map(([k, l]) => [k, t(l)])} onChange={clips => set({ clips })} />
        {value.clips === 0 && (
          <span className="field-hint">{duration
            ? (n > 1
                ? t('Selon la durée : {n} clips au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', { n, duration: fmtTime(duration) })
                : t('Selon la durée : 1 clip au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', { duration: fmtTime(duration) }))
            : t('Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.')}</span>
        )}
      </div>
      <div className="field">{t('Durée de chaque clip')}
        <Seg label={t('Durée de chaque clip')} value={di < 0 ? 'autre' : String(di)}
             options={[...DURATIONS.map(([l], i) => [String(i), t(l)] as [string, string]), ...(di < 0 ? [['autre', `${value.min_sec}–${value.max_sec} s`] as [string, string]] : [])]}
             onChange={v => { const d = DURATIONS[Number(v)]; if (d) set({ min_sec: d[1], max_sec: d[2] }) }} />
      </div>
      <div className="field">{t('Sous-titres')}
        <Seg<Style> label={t('Style des sous-titres')} value={value.style} options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} onChange={style => set({ style })} />
        <StylePreview style={value.style} />
      </div>
      <div className="field">{t('Cadrage 9:16')}
        <Seg<Layout> label={t('Cadrage')} value={value.layout} options={LAUNCH_LAYOUTS.map(l => [l, t(LAYOUT_LABEL[l])])} onChange={layout => set({ layout })} />
      </div>
    </>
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
