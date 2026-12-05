// Choix « Dérush des clips » du lancement d'un projet et des réglages par défaut : même rythme pour chaque moment trouvé.
import { View } from 'react-native'
import type { DerushChoice as Choice } from '../../../core/clip.ts'
import { DERUSH_CHOICES, DERUSH_HINT } from '../../../core/clip-derush.ts'
import { t } from '../../../lib/i18n'
import { Seg, Txt } from '../../../ui/kit'
import { space } from '../../../ui/theme'

export function DerushChoice({ value, onChange }: { value: Choice | undefined; onChange(v: Choice): void }) {
  const v = value || 'none'
  return (
    <View style={{ gap: space.sm }}>
      <Txt small bold>{t('Dérush des clips')}</Txt>
      <Seg<Choice> label={t('Dérush des clips')} value={v} options={DERUSH_CHOICES.map(([k, l]) => [k, t(l)])} onChange={onChange} />
      <Txt size={12} muted>{t(DERUSH_HINT[v])}</Txt>
    </View>
  )
}
