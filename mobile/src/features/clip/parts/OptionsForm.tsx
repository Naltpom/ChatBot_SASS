// Réglages d'un découpage : ce que fait l'IA, validation des moments, nombre et durée des clips, sous-titres, cadrage,
// consigne pour Claude et ses idées de consignes.
import { useState, type ReactNode } from 'react'
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native'
import {
  DURATIONS, LAYOUT_LABEL, STYLE_LABEL, autoClips, fmtTime, fmtUsd, type Layout, type Options, type Source, type Style,
  type SuggestCost,
} from '../../../core/clip.ts'
import { ApiError } from '../../../lib/http'
import { t } from '../../../lib/i18n'
import { Button, Field, Msg, Seg, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { SwitchRow } from '../../admin/ui'
import { clipError, suggest } from '../api'
import type { OptionsFormProps } from '../contracts'
import { durationChoice, durationOf } from './parts-logic'
import { StylePreview } from './StylePreview'

const COUNTS = [3, 5, 8, 12]
const FRAMINGS: Layout[] = ['auto', 'center', 'blur']
const MONTAGE_MAX = 800
const INSTRUCTIONS_MAX = 1000
const noKeyText = () => t('Ajoutez une clé Anthropic dans les réglages pour avoir des idées de consignes.')
const modes = () => [
  ['ai', t('Clips + montage'), t('Chaque clip arrive monté (calques, tête, élément suivi), noté et prêt à valider.')],
  ['simple', t('Clips seulement'), t('Les meilleurs moments, cadrés simplement ; montage par l’IA à la demande, clip par clip.')],
] as const

function Section({ label, children }: { label: string; children: ReactNode }) {
  return <View style={{ gap: space.sm }}><Txt small bold>{label}</Txt>{children}</View>
}

function ModeChoice({ value, onChange }: { value: 'ai' | 'simple'; onChange(v: 'ai' | 'simple'): void }) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={t('Ce que fait l’IA')} style={{ flexDirection: 'row', gap: space.sm }}>
      {modes().map(([k, title, text]) => {
        const on = value === k
        return (
          <Pressable key={k} onPress={() => onChange(k)} accessibilityRole="radio" accessibilityState={{ checked: on }}
            style={({ pressed }) => ({ flex: 1, gap: 4, padding: space.md, borderRadius: radius.md, opacity: pressed ? 0.75 : 1,
              borderWidth: on ? 2 : StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border, backgroundColor: on ? c.infoBg : c.surface })}>
            <Txt small bold>{title}</Txt>
            <Txt size={12} muted>{text}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}

function autoHint(duration: number | null, minSec: number): string {
  if (!duration) return t('Selon la durée de la vidéo : 3 clips pour 2 min, 6 pour 10 min, 11 pour 30 min, 15 au-delà d’une heure. Claude ne garde que les moments qui le méritent.')
  const n = autoClips(duration, minSec)
  const vars = { n, duration: fmtTime(duration) }
  return n > 1
    ? t('Selon la durée : {n} clips au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', vars)
    : t('Selon la durée : {n} clip au plus pour cette vidéo ({duration}). Claude ne garde que les moments qui le méritent.', vars)
}

export function OptionsForm({ value, onChange, settings, duration, withInstructions = true, source, jobId, onCost, disabled }: OptionsFormProps) {
  const set = (p: Partial<Options>) => onChange({ ...value, ...p })
  const mode = value.montage || 'ai'
  const review = value.review ?? true
  const choice = durationChoice(value.min_sec, value.max_sec)
  const durations: [string, string][] = [
    ...DURATIONS.map(([l], i): [string, string] => [String(i), t(l)]),
    ...(choice === 'autre' ? [['autre', t('{min}–{max} s', { min: value.min_sec, max: value.max_sec })] as [string, string]] : []),
  ]
  return (
    <View pointerEvents={disabled ? 'none' : 'auto'} style={{ gap: space.lg, opacity: disabled ? 0.5 : 1 }}>
      {withInstructions ? (
        <Section label={t('Ce que fait l’IA')}>
          <ModeChoice value={mode} onChange={montage => set({ montage })} />
          {mode === 'ai' ? (
            <Field label={t('Consigne de montage')} maxLength={MONTAGE_MAX} value={value.montage_instructions || ''}
              onChangeText={montage_instructions => set({ montage_instructions })}
              hint={t('Facultatif, pour tous les clips. Ex. : « tête en rond dans un coin, jeu en plein écran ».')} />
          ) : null}
        </Section>
      ) : null}
      <SwitchRow label={t('Je valide les moments avant le rendu')} value={review} onChange={v => set({ review: v })} disabled={disabled}
        hint={review
          ? t('Revue clip par clip dans le studio : vous validez, modifiez ou supprimez chaque clip ; il est créé dès qu’il est validé.')
          : t('Tout automatique : les clips sont rendus directement.')} />
      <Section label={t('Nombre de clips')}>
        <Seg label={t('Nombre de clips')} value={value.clips} options={[[0, t('Auto')], ...COUNTS.map((n): [number, string] => [n, String(n)])]} onChange={clips => set({ clips })} />
        {value.clips === 0 ? <Txt size={12} muted>{autoHint(duration, value.min_sec)}</Txt> : null}
      </Section>
      <Section label={t('Durée de chaque clip')}>
        <Seg label={t('Durée de chaque clip')} value={choice} options={durations}
          onChange={v => { const d = durationOf(v); if (d) set(d) }} />
      </Section>
      <Section label={t('Sous-titres')}>
        <Seg<Style> label={t('Style des sous-titres')} value={value.style}
          options={(Object.entries(STYLE_LABEL) as [Style, string][]).map(([k, l]) => [k, t(l)])} onChange={style => set({ style })} />
        <StylePreview style={value.style} />
      </Section>
      <Section label={t('Cadrage 9:16')}>
        <Seg<Layout> label={t('Cadrage')} value={value.layout} options={FRAMINGS.map(l => [l, t(LAYOUT_LABEL[l])])} onChange={layout => set({ layout })} />
      </Section>
      {withInstructions ? (
        <Field label={t('Consigne pour Claude')} multiline maxLength={INSTRUCTIONS_MAX} value={value.instructions || ''}
          onChangeText={instructions => set({ instructions })}
          hint={t('Facultatif. Ex. : « les moments drôles », « les conseils concrets », « en anglais ».')} />
      ) : null}
      {withInstructions && source
        ? <Ideas source={source} jobId={jobId} onCost={onCost} noKey={settings ? !settings.has_key : false} onPick={instructions => set({ instructions })} />
        : null}
    </View>
  )
}

type Idea = { label: string; instruction: string }

/** « ✨ Idées de l'IA » : Claude lit le titre, la description, les chapitres et la miniature, et propose des consignes. */
function Ideas({ source, jobId, onCost, onPick, noKey }: {
  source: Source; jobId?: string; onCost?(c: SuggestCost): void; onPick(instruction: string): void; noKey: boolean
}) {
  const { c } = useTheme()
  const [items, setItems] = useState<Idea[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [cost, setCost] = useState(0)
  const ask = async () => {
    setBusy(true); setErr('')
    try {
      const r = await suggest(source, jobId)
      setItems(r.items); setCost(n => n + r.cost.usd); onCost?.(r.cost)
    } catch (e) {
      setErr(e instanceof ApiError && e.status === 409 ? noKeyText() : clipError(e))
    } finally { setBusy(false) }
  }
  if (noKey) return <Msg kind="info">{noKeyText()}</Msg>
  return (
    <View style={{ gap: space.sm }}>
      <Button small title={busy ? t('Claude regarde la vidéo…') : items ? t('✨ Autres idées') : t('✨ Idées de l’IA pour cette vidéo')}
        onPress={ask} disabled={busy} style={{ alignSelf: 'flex-start' }} />
      {busy ? <ActivityIndicator color={c.muted} style={{ alignSelf: 'flex-start' }} /> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {cost > 0 ? <Txt size={12} muted>{t('Idées : {cost}', { cost: fmtUsd(cost) })}</Txt> : null}
      {items ? (
        <View accessibilityRole="list" accessibilityLabel={t('Idées de consignes')} style={{ gap: 6 }}>
          {items.map(i => (
            <Pressable key={i.instruction} onPress={() => onPick(i.instruction)} accessibilityRole="button" accessibilityHint={i.instruction}
              style={({ pressed }) => ({ gap: 2, padding: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2,
                borderColor: c.border, backgroundColor: pressed ? c.surface2 : c.surface })}>
              <Txt small bold>{i.label}</Txt>
              <Txt size={12} muted>{i.instruction}</Txt>
            </Pressable>
          ))}
        </View>
      ) : null}
    </View>
  )
}
