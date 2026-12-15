// Champs modifiables d'un épisode : titre, description, numéros et type. Le son vient de la publication et ne change
// pas ici.
import { View } from 'react-native'
import { EPISODE_TYPE_LABEL, EPISODE_TYPES } from '../../../../core/apps/content/composer/podcast.ts'
import type { EpisodeEdit } from './logic.ts'
import { t } from '../../../../lib/i18n'
import { Chip, Field, Row, Txt } from '../../../../ui/kit'
import { space } from '../../../../ui/theme'

export function EpisodeForm({ value: d, set }: { value: EpisodeEdit; set: (patch: Partial<EpisodeEdit>) => void }) {
  return (
    <>
      <Field label={t('Titre')} value={d.title} maxLength={255} onChangeText={title => set({ title })} />
      <Field label={t('Description')} multiline value={d.description} maxLength={4000} onChangeText={description => set({ description })} />
      <Row gap={space.sm} style={{ alignItems: 'flex-start' }}>
        <Field style={{ flex: 1 }} label={t('N° d’épisode')} value={d.number} keyboardType="number-pad" maxLength={6} onChangeText={number => set({ number })} />
        <Field style={{ flex: 1 }} label={t('Saison')} value={d.season} keyboardType="number-pad" maxLength={6} onChangeText={season => set({ season })} />
      </Row>
      <View style={{ gap: space.sm }}>
        <Txt small bold>{t('Type')}</Txt>
        <Row gap={6} wrap>
          {EPISODE_TYPES.map(x => <Chip key={x} label={t(EPISODE_TYPE_LABEL[x])} selected={d.type === x} onPress={() => set({ type: x })} />)}
        </Row>
      </View>
    </>
  )
}
