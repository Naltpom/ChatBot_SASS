// Grille des types de publication : chaque carte choisit son type, son (i) ouvre la fenêtre d'infos du type.
// Le (i) est un bouton frère de la carte et non un enfant : deux zones touchables imbriquées se volent le toucher et
// le lecteur d'écran n'en annonce qu'une. Il reste actif sur une carte grisée : la fenêtre dit quels réseaux reçoivent
// le type.
import * as Haptics from 'expo-haptics'
import { Pressable, StyleSheet, View } from 'react-native'
import type { PostKind } from '../../../lib/api'
import { KIND_GLYPHS } from '../../../core/apps/content/composer/post-kinds.ts'
import { t } from '../../../lib/i18n'
import { Glyph } from '../../../ui/Glyph'
import { Icon, Row, Txt } from '../../../ui/kit'
import { radius, space, useTheme } from '../../../ui/theme'
import { KIND_LABEL, type KindCard as Card } from './compose'

const COLUMNS = 3
const GAP = space.md
const CARD_MIN_HEIGHT = 100
const GLYPH_SIZE = 32
const LABEL_SIZE = 17
const INFO_SIZE = 44
const INFO_DOT = 22
const OFF_OPACITY = 0.4

function KindCard({ card, on, busy, onChange, onInfo }:
  { card: Card; on: boolean; busy?: boolean; onChange: (k: PostKind) => void; onInfo: (k: PostKind) => void }) {
  const { c } = useTheme()
  const { kind, off, reason } = card
  const name = t(KIND_LABEL[kind])
  const fg = on ? c.onPrimary : c.primary
  const locked = busy || off
  return (
    <View style={{ flex: 1 }}>
      <Pressable onPress={() => { if (locked) return; Haptics.selectionAsync().catch(() => {}); onChange(kind) }} disabled={locked}
        accessibilityRole="radio" accessibilityState={{ checked: on, disabled: !!locked }} accessibilityLabel={name}
        accessibilityHint={reason ? t(reason.text, reason.values) : undefined}
        style={({ pressed }) => ({ flex: 1, minHeight: CARD_MIN_HEIGHT, alignItems: 'center', justifyContent: 'center', gap: space.sm,
          paddingHorizontal: space.xs, paddingVertical: space.md, borderRadius: radius.lg,
          backgroundColor: on ? c.primary : c.surface, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: on ? c.primary : c.border,
          opacity: locked ? OFF_OPACITY : pressed ? 0.7 : 1 })}>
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

/** Œil ouvert : types indisponibles visibles ; fermé : masqués. Interrupteur au libellé fixe : l'état passe par
 *  `aria-checked`, lu sur iOS, Android et le web. */
function HideToggle({ hidden, onToggle }: { hidden: boolean; onToggle: () => void }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onToggle} accessibilityRole="switch" aria-checked={hidden}
      accessibilityLabel={t('Masquer les types indisponibles')} hitSlop={6}
      style={({ pressed }) => ({ width: INFO_SIZE, height: INFO_SIZE, alignItems: 'center', justifyContent: 'center',
        borderRadius: INFO_SIZE / 2, opacity: pressed ? 0.6 : 1 })}>
      <Icon name={hidden ? 'eye-off' : 'eye'} size={22} color={c.muted} />
    </Pressable>
  )
}

export function KindChoice({ label: text, cards, value, onChange, onInfo, disabled, hidden, onToggleHidden }: {
  label: string; cards: Card[]; value: PostKind; onChange: (k: PostKind) => void; onInfo: (k: PostKind) => void; disabled?: boolean
  /** Types indisponibles masqués ; null : aucun type indisponible, pas de bouton œil. */
  hidden: boolean | null
  onToggleHidden: () => void
}) {
  const rows: Card[][] = []
  for (let i = 0; i < cards.length; i += COLUMNS) rows.push(cards.slice(i, i + COLUMNS))
  return (
    <View style={{ gap: space.sm }}>
      <Row style={{ justifyContent: 'space-between', minHeight: INFO_SIZE }}>
        <Txt bold size={LABEL_SIZE} style={{ fontWeight: '700' }}>{text}</Txt>
        {hidden === null ? null : <HideToggle hidden={hidden} onToggle={onToggleHidden} />}
      </Row>
      <View style={{ gap: GAP }} accessibilityRole="radiogroup" accessibilityLabel={text}>
        {rows.map(row => (
          <Row key={row.map(r => r.kind).join('|')} gap={GAP} style={{ alignItems: 'stretch' }}>
            {row.map(card => <KindCard key={card.kind} card={card} on={card.kind === value} busy={disabled} onChange={onChange} onInfo={onInfo} />)}
            {Array.from({ length: COLUMNS - row.length }, (_, i) => <View key={`vide-${i}`} style={{ flex: 1 }} />)}
          </Row>
        ))}
      </View>
    </View>
  )
}
