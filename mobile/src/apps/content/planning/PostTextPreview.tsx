// Aperçu d'une publication sans fichier, rendue comme un post : compte, texte entier (replié au-delà d'environ
// 12 lignes), choix du sondage, texte long dépliable, suites du fil numérotées.
import { useState } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { previewTexts, type PreviewLayout } from '../../../core/socle/post-preview.ts'
import type { Post } from '../../../lib/api'
import { t } from '../../../lib/i18n'
import { PlatformLogo, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { CLAMP_LINES, needsClamp } from './download-logic'

function Clamped({ text }: { text: string }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  const long = needsClamp(text)
  return (
    <View style={{ gap: 2 }}>
      <Txt numberOfLines={long && !open ? CLAMP_LINES : undefined} selectable>{text}</Txt>
      {long ? (
        <Pressable onPress={() => setOpen(o => !o)} accessibilityRole="button" style={{ minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' }}>
          <Txt small bold color={c.accent}>{open ? t('Voir moins') : t('Voir plus')}</Txt>
        </Pressable>
      ) : null}
    </View>
  )
}

function LongText({ text }: { text: string }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  return (
    <View style={{ gap: space.xs, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
      <Pressable onPress={() => setOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        style={{ minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' }}>
        <Txt small bold color={c.accent}>{open ? t('Masquer le texte long') : t('Lire le texte long')}</Txt>
      </Pressable>
      {open ? <Txt selectable>{text}</Txt> : null}
    </View>
  )
}

export function PostTextPreview({ post, layout }: { post: Post; layout: PreviewLayout }) {
  const { c } = useTheme()
  const texts = previewTexts(post)
  const target = post.targets.find(x => x.status !== 'CANCELLED') ?? post.targets[0]
  const text = texts.text ?? post.title
  return (
    <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border, padding: space.lg, gap: space.sm }}>
      {target ? (
        <Row gap={6}>
          <PlatformLogo platform={target.platform} size={18} />
          {target.account_name ? <Txt small bold numberOfLines={1}>{target.account_name}</Txt> : null}
        </Row>
      ) : null}
      {text ? <Clamped text={text} /> : null}
      {layout === 'poll' && texts.choices.length ? (
        <View style={{ gap: space.xs }} accessibilityLabel={t('Choix du sondage')}>
          {texts.choices.map((choice, i) => (
            <View key={`${i}-${choice}`} style={{ minHeight: 40, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
              paddingHorizontal: space.md, justifyContent: 'center' }}>
              <Txt>{choice}</Txt>
            </View>
          ))}
        </View>
      ) : null}
      {layout === 'long_text' && texts.longText ? <LongText text={texts.longText} /> : null}
      {layout === 'thread' && texts.thread.length ? texts.thread.map((part, i) => (
        <View key={`${i}-${part.slice(0, 12)}`} style={{ flexDirection: 'row', gap: space.sm, borderTopWidth: StyleSheet.hairlineWidth, borderColor: c.border, paddingTop: space.sm }}>
          <Txt small bold muted>{`${i + 2}.`}</Txt>
          <View style={{ flex: 1 }}><Clamped text={part} /></View>
        </View>
      )) : null}
    </View>
  )
}
