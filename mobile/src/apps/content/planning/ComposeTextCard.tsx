// Nouvelle publication, étape 1 : titre et légende (ou question, texte affiché, premier post pour Threads), puis la
// saisie propre au sondage, au texte long et au fil.
import { Pressable, StyleSheet, View } from 'react-native'
import type { Config, PostKind } from '../../../lib/api'
import { locale, t } from '../../../lib/i18n'
import { Field, Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { showDialog } from '../../../ui/dialog'
import { CAPTION_MAX, threadsLength } from './compose'
import { ThreadsKindFields } from './ThreadsKindFields'
import { isThreadsTextKind, THREADS_CAPTION, threadsKindLimits, type ThreadsKindState } from './threads-kind'

export function ComposeTextCard({ kind, title, onTitle, caption, onCaption, count, captionOpen, onToggleCaption, threads, onThreads, config, busy, onLayoutY }: {
  kind: PostKind
  title: string
  onTitle: (v: string) => void
  caption: string
  onCaption: (v: string) => void
  count: { chars: number; tags: number }
  captionOpen: boolean
  onToggleCaption: () => void
  threads: ThreadsKindState
  onThreads: (v: ThreadsKindState) => void
  config: Config | null
  busy: boolean
  /** Position de la carte dans l'écran, pour y descendre quand elle apparaît. */
  onLayoutY: (y: number) => void
}) {
  const { c } = useTheme()
  const tk = isThreadsTextKind(kind) ? THREADS_CAPTION[kind] : null
  return (
    <View onLayout={e => onLayoutY(e.nativeEvent.layout.y)}
      style={{ backgroundColor: c.surface, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border }}>
      <View style={{ gap: 6 }}>
        <Row gap={6}>
          <Txt small bold>{t('Titre')}</Txt>
          <Pressable hitSlop={10} accessibilityRole="button" accessibilityLabel={t('À quoi sert le titre')}
            onPress={() => showDialog(t('Titre'), t('Le titre est le nom de la publication dans votre planning. Il est aussi proposé aux réseaux qui acceptent un titre (modifiable pour chacun dans les réglages).'))}>
            <Icon name="info" size={16} color={c.muted} />
          </Pressable>
        </Row>
        <Field value={title} maxLength={200} editable={!busy} onChangeText={onTitle} accessibilityLabel={t('Titre')} placeholder={t('Ex. : Tuto coiffure en 30 secondes')} />
      </View>
      <View style={{ gap: 6 }}>
        <Row style={{ justifyContent: 'space-between' }}>
          <Txt small bold>{t(tk ? tk.label : 'Légende')}</Txt>
          {caption.length > 120 ? (
            <Pressable hitSlop={10} onPress={onToggleCaption} accessibilityRole="button" accessibilityState={{ expanded: captionOpen }}>
              <Txt small bold color={c.accent}>{captionOpen ? t('Réduire') : t('Tout afficher')}</Txt>
            </Pressable>
          ) : null}
        </Row>
        <Field value={caption} maxLength={CAPTION_MAX} editable={!busy} onChangeText={onCaption} multiline accessibilityLabel={t(tk ? tk.label : 'Légende')}
          placeholder={tk ? t(tk.placeholder) : kind === 'video' ? t('Le texte sous la vidéo, avec vos #hashtags') : t('Le texte de la publication, avec vos #hashtags')} style={captionOpen ? undefined : { maxHeight: 150 }}
          hint={tk ? t('{n} / {max} caractères.', { n: threadsLength(caption).toLocaleString(locale()), max: threadsKindLimits(config).text.toLocaleString(locale()) })
            : t(count.tags > 1 ? '{chars} / {max} · {tags} hashtags' : '{chars} / {max} · {tags} hashtag', { chars: count.chars.toLocaleString(locale()), max: CAPTION_MAX.toLocaleString(locale()), tags: count.tags })} />
      </View>
      {isThreadsTextKind(kind) ? <ThreadsKindFields kind={kind} value={threads} onChange={onThreads} limits={threadsKindLimits(config)} busy={busy} /> : null}
    </View>
  )
}
