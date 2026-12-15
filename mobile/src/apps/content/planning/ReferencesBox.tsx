// Références d'une publication (ex. url_music = lien de la partition) citées par les mots-clés ({url_music}) :
// lecture seule dans l'app, modifiables sur le site (fiche « Publication » du planning). Rien sans valeur.
import { View } from 'react-native'
import type { Post } from '../../../lib/api'
import { Row, Txt } from '../../../ui/kit'
import { t } from '../../../lib/i18n'
import { space } from '../../../ui/theme'
import { postReferences } from './sheet'

export function ReferencesBox({ post }: { post: Post }) {
  const refs = postReferences(post)
  if (!refs.length) return null
  return (
    <View style={{ gap: 4 }} accessibilityLabel={t('Références')}>
      <Txt small bold muted accessibilityRole="header">{t('Références')}</Txt>
      {refs.map(([k, v]) => (
        <Row key={k} gap={space.xs} wrap>
          <Txt small muted>{`{${k}}`}</Txt>
          <Txt small selectable numberOfLines={2} style={{ flexShrink: 1 }}>{v}</Txt>
        </Row>
      ))}
      <Txt size={12} muted>{t('Citées par les mots-clés ; à modifier sur le site.')}</Txt>
    </View>
  )
}
