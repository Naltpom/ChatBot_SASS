// Petits éléments des listes : rangée de puces, tri, menu « … », vignette, en-tête de section.
import { Image } from 'expo-image'
import * as Haptics from 'expo-haptics'
import type { ReactNode } from 'react'
import { Pressable, ScrollView, StyleSheet, View } from 'react-native'
import type { ListState } from '../lib/list-hooks'
import { t } from '../lib/i18n'
import { Chip, Icon, Row, Sheet, Txt, type IconName } from './kit'
import { sortLabel } from './sort.ts'
import { radius, space, useTheme } from './theme'

/** Rangée de puces qui défile à l'horizontale (filtres, tris). */
export function ChipRow({ children, label }: { children: ReactNode; label: string }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} accessibilityLabel={label}
      contentContainerStyle={{ gap: space.sm, paddingVertical: 2 }} style={{ flexGrow: 0 }}>
      {children}
    </ScrollView>
  )
}

/** Tri : une puce par critère ; toucher le critère choisi inverse le sens. */
export function SortChips<S extends string>({ list, options }: { list: ListState<S>; options: [S, string][] }) {
  return (
    <ChipRow label={t('Trier par')}>
      {options.map(([s, l]) => (
        <Chip key={s} label={sortLabel(t(l), list.sort === s, list.order)} selected={list.sort === s} onPress={() => list.pick(s)} />
      ))}
    </ChipRow>
  )
}

export interface MenuItem { label: string; onPress: () => void; danger?: boolean; icon?: IconName }

/** Menu « … » : une feuille avec une ligne par action. */
export function ActionMenu({ visible, title, items, onClose }: { visible: boolean; title: string; items: MenuItem[]; onClose: () => void }) {
  const { c } = useTheme()
  return (
    <Sheet visible={visible} title={title} onClose={onClose}>
      <View style={{ backgroundColor: c.surface, borderRadius: radius.lg, overflow: 'hidden' }}>
        {items.map((it, i) => (
          <Pressable key={it.label} accessibilityRole="button" accessibilityLabel={it.label}
            onPress={() => { Haptics.selectionAsync().catch(() => {}); onClose(); setTimeout(it.onPress, 250) }}
            style={({ pressed }) => ({ minHeight: 52, paddingHorizontal: space.lg, flexDirection: 'row', alignItems: 'center', gap: space.md,
              borderTopWidth: i ? StyleSheet.hairlineWidth : 0, borderColor: c.border, opacity: pressed ? 0.6 : 1 })}>
            {it.icon ? <Icon name={it.icon} size={20} color={it.danger ? c.danger : c.text} /> : null}
            <Txt color={it.danger ? c.danger : c.text}>{it.label}</Txt>
          </Pressable>
        ))}
      </View>
    </Sheet>
  )
}

/** Vignette d'une vidéo (ou un fond neutre). */
export function Thumb({ uri, w, h }: { uri: string | null | undefined; w: number; h: number }) {
  const { c } = useTheme()
  return uri
    ? <Image source={{ uri }} recyclingKey={uri} style={{ width: w, height: h, borderRadius: 10, backgroundColor: c.surface2 }} contentFit="cover" accessibilityIgnoresInvertColors />
    : <View style={{ width: w, height: h, borderRadius: 10, backgroundColor: c.surface2 }} />
}

/** Ligne d'en-tête de section : titre et lien à droite. */
export function SectionHead({ title, action, onAction }: { title: string; action?: string; onAction?: () => void }) {
  const { c } = useTheme()
  return (
    <Row style={{ justifyContent: 'space-between', minHeight: 44 }}>
      <Txt size={18} bold accessibilityRole="header" style={{ flex: 1 }}>{title}</Txt>
      {action && onAction ? (
        <Pressable onPress={onAction} accessibilityRole="link" hitSlop={8} style={{ minHeight: 44, justifyContent: 'center', paddingHorizontal: 4 }}>
          <Txt bold color={c.accent}>{action}</Txt>
        </Pressable>
      ) : null}
    </Row>
  )
}
