// Réglages d'un découpage. Au lancement : ce que fait l'IA, validation des moments, consigne et idées de Claude, puis
// sections repliables avec leur résumé (réglages des clips, programmation automatique, avancé). Dans les réglages par
// défaut : les champs à plat, sans consigne.
import type { ReactNode } from 'react'
import { Pressable, StyleSheet, View, type ViewStyle } from 'react-native'
import {
  DURATIONS, LAUNCH_LAYOUTS, LAYOUT_LABEL, STYLE_LABEL, autoClips, fmtTime, type Layout, type Options, type Style,
} from '../../../../core/apps/clip/jobs/clip.ts'
import { NO_KEY, launchMode } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { claudeReady } from '../../../../core/apps/clip/jobs/clip-access.ts'
import { autoScheduleSummary, clipSettingsSummary, type HomePhrase } from '../../../../core/apps/clip/jobs/clip-home.ts'
import { t } from '../../../../lib/i18n'
import { Field, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { SwitchRow } from '../../../../ui/pill'
import type { OptionsFormProps } from '../contracts'
import { AutoScheduleBox } from './AutoSchedule'
import { ChoiceSeg } from './Choice'
import { DerushChoice } from './DerushChoice'
import { Fold } from './Fold'
import { CLIP_COUNTS } from './home-texts'
import { Ideas } from './Ideas'
import { durationChoice, durationOf } from './parts-logic'
import { StylePreview } from './StylePreview'

const MONTAGE_MAX = 800
const INSTRUCTIONS_MAX = 1000

/** Phrases traduites puis jointes par « · ». */
export const joinPhrases = (parts: HomePhrase[]): string => parts.map(p => t(p.text, p.vars)).join(' · ')

export function OptionsForm({ value, onChange, settings, duration, withInstructions = true, source, jobId, onCost, disabled, auto, advanced }: OptionsFormProps) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const hasKey = !settings || claudeReady(settings)
  const mode = launchMode(value, hasKey)
  const lock: ViewStyle = { gap: space.lg, opacity: disabled ? 0.5 : 1 }
  if (!withInstructions) {
    return (
      <View pointerEvents={disabled ? 'none' : 'auto'} style={lock}>
        <ReviewSwitch value={value} set={set} />
        <DerushChoice value={value.derush} onChange={derush => set({ derush })} />
        <ClipFields value={value} set={set} duration={duration} />
      </View>
    )
  }
  const byAi = mode === 'ai'
  const showAuto = !!auto && (byAi || !hasKey)
  const autoProblem = auto ? [...auto.problems.map(x => t(x)), ...auto.creatorProblems][0] : undefined
  return (
    <View pointerEvents={disabled ? 'none' : 'auto'} style={lock}>
      <ModeChoice value={mode} hasKey={hasKey} onChange={montage => set({ montage })} />
      <ReviewSwitch value={value} set={set} />
      {hasKey ? (
        <View style={{ gap: space.sm }}>
          <Field label={t('Consigne pour Claude')} multiline maxLength={INSTRUCTIONS_MAX} value={value.instructions || ''}
            onChangeText={instructions => set({ instructions })}
            hint={t('Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».')} />
          {source ? <Ideas source={source} jobId={jobId} onCost={onCost} onPick={instructions => set({ instructions })} /> : null}
        </View>
      ) : null}
      <View style={{ gap: space.sm }}>
        <Fold icon="settings" title={t('Réglages des clips')} summary={joinPhrases(clipSettingsSummary(value, byAi))}>
          {byAi ? (
            <Field label={t('Consigne de montage')} maxLength={MONTAGE_MAX} value={value.montage_instructions || ''}
              onChangeText={montage_instructions => set({ montage_instructions })}
              hint={t('Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».')} />
          ) : null}
          <DerushChoice value={value.derush} onChange={derush => set({ derush })} />
          {byAi ? <AiPicked /> : <ClipFields value={value} set={set} duration={duration} />}
        </Fold>
        {showAuto && auto ? (
          <Fold icon="calendar" title={t('Programmer automatiquement')} alert={autoProblem}
            summary={joinPhrases(autoScheduleSummary({
              hasKey, on: auto.prefs.on, accounts: auto.chosen.length, perDay: auto.prefs.perDay, from: auto.prefs.from, to: auto.prefs.to,
            }))}>
            <AutoScheduleBox a={auto} hasKey={hasKey} license={source?.license} />
          </Fold>
        ) : null}
        {advanced ? <Fold icon="layers" title={t('Avancé')} summary={advanced.summary}>{advanced.content}</Fold> : null}
      </View>
    </View>
  )
}

/** « Ce que fait l'IA » : deux cartes à choix unique. */
function ModeChoice({ value, hasKey, onChange }: { value: 'ai' | 'simple'; hasKey: boolean; onChange(v: 'ai' | 'simple'): void }) {
  const { c } = useTheme()
  const modes = [
    ['ai', t('Clips + montage'), t('L’IA choisit les moments, coupe, sous-titre, cadre et relit le rendu.')],
    ['simple', t('Clips seulement'), t('Vous réglez nombre, durée, sous-titres et cadrage ; montage par l’IA à la demande.')],
  ] as const
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t('Ce que fait l’IA')}</Txt>
      <View accessibilityRole="radiogroup" accessibilityLabel={t('Ce que fait l’IA')} style={{ flexDirection: 'row', gap: space.sm }}>
        {modes.map(([k, title, text]) => {
          const on = value === k
          const off = k === 'ai' && !hasKey
          return (
            <Pressable key={k} onPress={() => onChange(k)} disabled={off} accessibilityRole="radio" accessibilityState={{ checked: on, disabled: off }}
              style={({ pressed }) => ({ flex: 1, gap: 4, minHeight: 44, padding: space.md, borderRadius: radius.md, opacity: off ? 0.5 : pressed ? 0.75 : 1,
                borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border, backgroundColor: on ? c.infoBg : c.surface })}>
              <Txt small bold>{title}</Txt>
              <Txt size={12} muted>{text}</Txt>
            </Pressable>
          )
        })}
      </View>
      {!hasKey ? <Txt size={12} muted>{t(NO_KEY)}</Txt> : null}
    </View>
  )
}

function ReviewSwitch({ value, set }: { value: Options; set(p: Partial<Options>): void }) {
  const review = value.review ?? true
  return (
    <SwitchRow label={t('Je valide les moments avant le rendu')} value={review} onChange={v => set({ review: v })}
      hint={review
        ? t('Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.')
        : t('Tout automatique : les clips sont rendus directement.')} />
  )
}

/** « Clips + montage » : ces réglages sont décidés par l'IA, clip par clip. */
function AiPicked() {
  const { c } = useTheme()
  return (
    <View accessibilityLabel={t('Réglages choisis par l’IA')} style={{ padding: space.md, borderRadius: radius.md, backgroundColor: c.infoBg }}>
      <Txt small>{t('Nombre de clips, durée, sous-titres et cadrage 9:16 : choisis par l’IA pour chaque clip, d’après ce qui est affiché (texte incrusté, score, visages…), puis relus sur le rendu. Vos consignes priment.')}</Txt>
    </View>
  )
}

function autoHint(duration: number | null, minSec: number): string {
  if (!duration) return t('Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.')
  const n = autoClips(duration, minSec)
  return n > 1
    ? t('Selon la durée : {n} clips au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', { n, duration: fmtTime(duration) })
    : t('Selon la durée : 1 clip au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', { duration: fmtTime(duration) })
}

function Setting({ label, children }: { label: string; children: ReactNode }) {
  return <View style={{ gap: space.sm }}><Txt small bold>{label}</Txt>{children}</View>
}

function ClipFields({ value, set, duration }: { value: Options; set(p: Partial<Options>): void; duration: number | null }) {
  const choice = durationChoice(value.min_sec, value.max_sec)
  const durations: [string, string][] = [
    ...DURATIONS.map(([l], i): [string, string] => [String(i), t(l)]),
    ...(choice === 'autre' ? [['autre', t('{min}–{max} s', { min: value.min_sec, max: value.max_sec })] as [string, string]] : []),
  ]
  return (
    <>
      <Setting label={t('Nombre de clips')}>
        <ChoiceSeg label={t('Nombre de clips')} value={value.clips} options={CLIP_COUNTS.map(([n, l]) => [n, t(l)])} onChange={clips => set({ clips })} />
        {value.clips === 0 ? <Txt size={12} muted>{autoHint(duration, value.min_sec)}</Txt> : null}
      </Setting>
      <Setting label={t('Durée de chaque clip')}>
        <ChoiceSeg label={t('Durée de chaque clip')} value={choice} options={durations} onChange={v => { const d = durationOf(v); if (d) set(d) }} />
      </Setting>
      <Setting label={t('Sous-titres')}>
        <ChoiceSeg<Style> label={t('Style des sous-titres')} value={value.style}
          options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} onChange={style => set({ style })} />
        <StylePreview style={value.style} />
      </Setting>
      <Setting label={t('Cadrage 9:16')}>
        <ChoiceSeg<Layout> label={t('Cadrage')} value={value.layout} options={LAUNCH_LAYOUTS.map(l => [l, t(LAYOUT_LABEL[l])])} onChange={layout => set({ layout })} />
      </Setting>
    </>
  )
}
