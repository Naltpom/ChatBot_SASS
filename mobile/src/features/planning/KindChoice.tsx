// Grille des types de publication : chaque carte choisit son type, son (i) ouvre la fenêtre d'infos du type.
// Le (i) est un bouton frère de la carte et non un enfant : deux zones touchables imbriquées se volent le toucher et
// le lecteur d'écran n'en annonce qu'une.
import * as Haptics from 'expo-haptics'
import { Pressable, StyleSheet, View } from 'react-native'
import type { PostKind } from '../../lib/api'
import { KIND_GLYPHS } from '../../core/post-kinds.ts'
import { t } from '../../lib/i18n'
import { Glyph } from '../../ui/Glyph'
import { Icon, Row, Txt } from '../../ui/kit'
import { radius, space, useTheme } from '../../ui/theme'
import { KIND_LABEL } from './compose'

const COLUMNS = 3
const GAP = space.md
const CARD_MIN_HEIGHT = 100
const GLYPH_SIZE = 32
const LABEL_SIZE = 17
const INFO_SIZE = 44
const INFO_DOT = 22

function KindCard({ kind, on, disabled, onChange, onInfo }:
  { kind: PostKind; on: boolean; disabled?: boolean; onChange: (k: PostKind) => void; onInfo: (k: PostKind) => void }) {
  const { c } = useTheme()
  const name = t(KIND_LABEL[kind])
  const fg = on ? c.onPrimary : c.primary
  return (
    <View style={{ flex: 1 }}>
      <Pressable onPress={() => { if (disabled) return; Haptics.selectionAsync().catch(() => {}); onChange(kind) }} disabled={disabled}
        accessibilityRole="radio" accessibilityState={{ checked: on, disabled: !!disabled }} accessibilityLabel={name}
        style={({ pressed }) => ({ flex: 1, minHeight: CARD_MIN_HEIGHT, alignItems: 'center', justifyContent: 'center', gap: space.sm,
          paddingHorizontal: space.xs, paddingVertical: space.md, borderRadius: radius.lg,
          backgroundColor: on ? c.primary : c.surface, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border,
          opacity: disabled ? 0.4 : pressed ? 0.7 : 1 })}>
        <Glyph d={KIND_GLYPHS[kind]} size={GLYPH_SIZE} color={fg} />
        <Txt bold center size={LABEL_SIZE} numberOfLines={2} color={on ? c.onPrimary : c.text} style={{ fontWeight: '700' }}>{name}</Txt>
      </Pressable>
      <Pressable onPress={() => onInfo(kind)} accessibilityRole="button" accessibilityLabel={t('Infos sur {type}', { type: name })}
        style={({ pressed }) => ({ position: 'absolute', top: 0, right: 0, width: INFO_SIZE, height: INFO_SIZE,
          alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.6 : 1 })}>
        <View style={{ width: INFO_DOT, height: INFO_DOT, borderRadius: INFO_DOT / 2, alignItems: 'center', justifyContent: 'center',
          backgroundColor: on ? c.onPrimary : c.surface2 }}>
          <Icon name="info" size={16} color={on ? c.primary : c.muted} />
        </View>
      </Pressable>
    </View>
  )
}

export function KindChoice({ label: text, kinds, value, onChange, onInfo, disabled }:
  { label: string; kinds: PostKind[]; value: PostKind; onChange: (k: PostKind) => void; onInfo: (k: PostKind) => void; disabled?: boolean }) {
  const rows: PostKind[][] = []
  for (let i = 0; i < kinds.length; i += COLUMNS) rows.push(kinds.slice(i, i + COLUMNS))
  return (
    <View style={{ gap: space.sm }} accessibilityRole="radiogroup" accessibilityLabel={text}>
      <Txt bold size={LABEL_SIZE} style={{ fontWeight: '700' }}>{text}</Txt>
      <View style={{ gap: GAP }}>
        {rows.map(row => (
          <Row key={row.join('|')} gap={GAP} style={{ alignItems: 'stretch' }}>
            {row.map(k => <KindCard key={k} kind={k} on={k === value} disabled={disabled} onChange={onChange} onInfo={onInfo} />)}
            {Array.from({ length: COLUMNS - row.length }, (_, i) => <View key={`vide-${i}`} style={{ flex: 1 }} />)}
          </Row>
        ))}
      </View>
    </View>
  )
}
