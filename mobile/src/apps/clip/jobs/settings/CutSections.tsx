// Réglages → « Découpage » : valeurs proposées à chaque nouveau projet, emplacement des sous-titres et de l'accroche,
// transcription.
import { useState } from 'react'
import { View } from 'react-native'
import { WHISPER_LABEL, optionsOf } from '../../../../core/apps/clip/jobs/clip-jobs.ts'
import { WHISPER_LANGS } from '../../../../core/apps/clip/jobs/clip-settings.ts'
import { t } from '../../../../lib/i18n'
import { useChanged } from '../../../../lib/hooks'
import { Card, Field, Row, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'
import { ChoiceChip } from '../parts/Choice'
import { OptionsForm } from '../parts/OptionsForm'
import { SaveNote } from '../parts/SaveNote'
import { PlacementFrame } from './PlacementFrame'
import type { SectionProps } from './useSettingsData'

const MAX_MIN = 240

export function DefaultsSection({ s, save, note }: SectionProps) {
  return (
    <Card style={{ gap: space.md }}>
      <Txt small muted>{t('Valeurs proposées à chaque nouveau projet ; modifiables au lancement.')}</Txt>
      <OptionsForm value={optionsOf(s)} settings={s} duration={null} withInstructions={false}
        onChange={o => save({ review: o.review, clips: o.clips, min_sec: o.min_sec, max_sec: o.max_sec, style: o.style, layout: o.layout, derush: o.derush }, 'defaults')} />
      <SaveNote note={note('defaults')} />
    </Card>
  )
}

export function PlacementSection({ s, save, note }: SectionProps) {
  return (
    <Card style={{ gap: space.md }}>
      <PlacementFrame value={{ sub_bottom: s.sub_bottom, sub_side: s.sub_side, hook_top: s.hook_top }} onChange={p => save(p, 'placement')}
        note={<SaveNote note={note('placement')} />} />
    </Card>
  )
}

export function WhisperSection({ s, save, note }: SectionProps) {
  const [maxText, setMaxText] = useState(String(s.max_source_min))
  const [maxErr, setMaxErr] = useState('')
  const maxChanged = useChanged(s.max_source_min)
  if (maxChanged) setMaxText(String(s.max_source_min))
  const commitMax = () => {
    const v = Number(maxText)
    if (Number.isInteger(v) && v >= 1 && v <= MAX_MIN) {
      setMaxErr('')
      if (v !== s.max_source_min) save({ max_source_min: v }, 'max_source_min')
      return
    }
    setMaxText(String(s.max_source_min))
    setMaxErr(t('Durée entre 1 et {max} minutes.', { max: MAX_MIN }))
  }
  return (
    <Card style={{ gap: space.lg }}>
      <Txt small muted>{t('Whisper écrit ce qui se dit dans la vidéo, mot à mot et minuté.')}</Txt>
      <View style={{ gap: 6 }}>
        <Txt small bold>{t('Modèle')}</Txt>
        <Txt size={12} muted>{t('Sur le processeur du serveur : « base » transcrit environ 15 fois plus vite que le temps réel, « small » environ 4 fois.')}</Txt>
        <Row gap={6} wrap>
          {s.whisper_models.map(m => (
            <ChoiceChip key={m} label={WHISPER_LABEL[m] ? t(WHISPER_LABEL[m]) : m} selected={s.whisper_model === m}
              onPress={() => { if (s.whisper_model !== m) save({ whisper_model: m }, 'whisper_model') }} />
          ))}
        </Row>
        <SaveNote note={note('whisper_model')} />
      </View>
      <View style={{ gap: 6 }}>
        <Txt small bold>{t('Langue')}</Txt>
        <Row gap={6} wrap>
          {WHISPER_LANGS.map(([k, label]) => (
            <ChoiceChip key={k} label={t(label)} selected={s.language === k} onPress={() => { if (s.language !== k) save({ language: k }, 'language') }} />
          ))}
        </Row>
        <SaveNote note={note('language')} />
      </View>
      <View style={{ gap: 6 }}>
        <Field label={t('Durée maximale d’une vidéo (minutes)')} value={maxText} onChangeText={setMaxText} onEndEditing={commitMax}
          keyboardType="number-pad" returnKeyType="done" maxLength={3} hint={t('De 1 à {max} minutes.', { max: MAX_MIN })} error={maxErr || null} />
        <SaveNote note={note('max_source_min')} />
      </View>
    </Card>
  )
}
