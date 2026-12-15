// Section Dérush de l'onglet Moment : rythme, réglages fins, calcul des coupes par le serveur, durée finale, message de
// l'IA et coût, puis les coupes (DerushCuts). Le calcul n'enregistre rien : les coupes partent avec le brouillon.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { fmtUsd, type Clip, type Cut, type Derush, type DerushChoice, type DerushResult, type DerushRhythm } from '../../../../core/apps/clip/jobs/clip.ts'
import {
  AI_NOTE, BREATH_RANGE, DERUSH_HINT, SETTING_LABEL, SILENCE_RANGE, TOO_SHORT, changeSetting, derushBody, derushPreset, derushValues,
  finalDuration, fmtSec, isDerushOn, tooShortAfterCuts, type DerushValues,
} from '../../../../core/apps/clip/editor/clip-derush.ts'
import { t } from '../../../../lib/i18n'
import { Button, Chip, Icon, Msg, Row, Txt } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { SwitchRow } from '../../../../ui/pill'
import { clipError, derush } from '../../api'
import { Slider } from '../parts/Slider'
import { DerushCuts } from './DerushCuts'
import { derushKey, derushStale, rhythmOptions } from './derush-logic'

const SWITCHES = ['fillers', 'false_starts', 'off_topic', 'keep_reactions'] as const
const SECONDS_STEP = 0.05

type Patch = Pick<Clip, 'derush' | 'cuts'>
type Result = { clip: string; notice: string | null; ai: DerushResult['ai']; usd: number | null }

export interface DerushPanelProps {
  jobId: string; clip: Clip; editable: boolean; t: number
  update(patch: Patch): void; seek(t: number): void
  /** Clé des bornes et réglages du dernier calcul, par clip ; gardée par le studio d'un onglet à l'autre. */
  computed: Readonly<Record<string, string>>; setComputed(id: string, key: string): void
}

export function DerushPanel(p: DerushPanelProps) {
  const { c } = useTheme()
  const { clip } = p
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [result, setResult] = useState<Result | null>(null)
  const rhythm: DerushRhythm = clip.derush?.rhythm || 'none'
  const on = isDerushOn(clip)
  const cuts = clip.cuts || []
  const off = !p.editable
  const shown = result?.clip === clip.id ? result : null
  const ai = shown ? AI_NOTE[shown.ai] : null
  // Coupes venues du serveur : leurs bornes et réglages sont notés au premier changement, pour signaler qu'elles sont à refaire.
  const changeDerush = (d: Derush) => {
    if (cuts.length && !(clip.id in p.computed)) p.setComputed(clip.id, derushKey(clip))
    p.update({ derush: d })
  }
  const setCuts = (next: Cut[]) => p.update({ cuts: next })

  const compute = async () => {
    const d = clip.derush
    if (!d || !on) return
    const { update, setComputed } = p
    setBusy(true); setErr('')
    try {
      const r = await derush(p.jobId, derushBody(clip, d))
      update({ derush: r.derush, cuts: r.cuts })
      setComputed(clip.id, derushKey({ ...clip, derush: r.derush }))
      setResult({ clip: clip.id, notice: r.notice, ai: r.ai, usd: r.cost?.usd ?? null })
    } catch (e) { setErr(clipError(e)) } finally { setBusy(false) }
  }

  return (
    <View accessibilityLabel={t('Dérush')}
      style={{ gap: space.sm, padding: space.md, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.border }}>
      <Row wrap style={{ justifyContent: 'space-between' }}>
        <Txt small bold>{t('Dérush')}</Txt>
        {on && cuts.length ? (
          <Txt small>{`${fmtSec(clip.end - clip.start)} → `}<Txt small bold>{fmtSec(finalDuration(clip))}</Txt></Txt>
        ) : null}
      </Row>
      <RhythmChoice value={rhythm} disabled={off} onChange={r => changeDerush(derushPreset(r))} />
      <Txt size={12} muted>{rhythm === 'custom' ? t('Réglages choisis à la main.') : t(DERUSH_HINT[rhythm])}</Txt>
      <FineSettings clip={clip} disabled={off || !on} onChange={changeDerush} />
      <Button small icon="bolt" loading={busy} disabled={off || !on || busy} onPress={compute} style={{ alignSelf: 'flex-start' }}
        title={busy ? t('Calcul des coupes…') : cuts.length ? t('Recalculer les coupes') : t('Calculer les coupes')} />
      {derushStale(clip, p.computed[clip.id]) ? <Txt size={12} color={c.warn}>{t('Réglages ou bornes changés : recalculez les coupes.')}</Txt> : null}
      {err ? <Msg kind="err">{err}</Msg> : null}
      {shown?.notice ? <Msg kind="info">{shown.notice}</Msg> : null}
      {ai ? <Txt size={12} muted={ai.tone !== 'info'}>{t(ai.text)}</Txt> : null}
      {shown?.usd != null ? <Txt size={12} muted>{t('Coût du dérush : {cost}', { cost: fmtUsd(shown.usd) })}</Txt> : null}
      {tooShortAfterCuts(clip) ? <Txt size={12} color={c.danger}>{t(TOO_SHORT)}</Txt> : null}
      <DerushCuts clip={clip} on={on} t={p.t} disabled={off} onSeek={p.seek} onChange={setCuts} />
    </View>
  )
}

/** Rythme : « Personnalisé » s'affiche quand un réglage fin a été changé, on ne le choisit pas. */
function RhythmChoice({ value, disabled, onChange }: { value: DerushRhythm; disabled: boolean; onChange(r: DerushChoice): void }) {
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={t('Rythme du dérush')}>
      <Row gap={6} wrap>
        {rhythmOptions(value).map(([k, label]) => (
          <Chip key={k} label={t(label)} selected={value === k}
            onPress={disabled || k === 'custom' || k === value ? undefined : () => onChange(k)} />
        ))}
      </Row>
    </View>
  )
}

/** Les six réglages du rythme, repliés ; en changer un donne « Personnalisé », sauf retour sur une ligne de la table. */
function FineSettings({ clip, disabled, onChange }: { clip: Clip; disabled: boolean; onChange(d: Derush): void }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  const values = derushValues(clip.derush)
  const set = (patch: Partial<DerushValues>) => onChange(changeSetting(clip.derush, patch))
  const seconds = (k: 'silence_min' | 'breath', range: readonly [number, number]) => (
    <View style={{ gap: 2 }}>
      <Row style={{ justifyContent: 'space-between' }}>
        <Txt small style={{ flex: 1 }}>{t(SETTING_LABEL[k])}</Txt>
        <Txt small bold style={{ fontVariant: ['tabular-nums'] }}>{fmtSec(values[k])}</Txt>
      </Row>
      <Slider label={t(SETTING_LABEL[k])} min={range[0]} max={range[1]} step={SECONDS_STEP} value={values[k]} disabled={disabled}
        onChange={v => set({ [k]: v })} />
    </View>
  )
  return (
    <View style={{ gap: space.xs }}>
      <Pressable onPress={() => setOpen(v => !v)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        style={{ flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44 }}>
        <Icon name={open ? 'down' : 'right'} size={14} color={c.muted} />
        <Txt small>{t('Réglages fins')}</Txt>
      </Pressable>
      {open ? (
        <View style={{ gap: space.sm, opacity: disabled ? 0.5 : 1 }}>
          {seconds('silence_min', SILENCE_RANGE)}
          {seconds('breath', BREATH_RANGE)}
          {SWITCHES.map(k => (
            <SwitchRow key={k} label={t(SETTING_LABEL[k])} value={values[k]} disabled={disabled} onChange={v => set({ [k]: v })} />
          ))}
        </View>
      ) : null}
    </View>
  )
}
