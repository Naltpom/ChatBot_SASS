// Section repliable : titre, résumé de ce qui est choisi (ou ce qui bloque, en couleur), chevron ; le contenu s'ouvre
// dessous.
import { useState, type ReactNode } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { Icon, Txt, type IconName } from '../../../../ui/kit'
import { radius, space, useTheme } from '../../../../ui/theme'
import { TOUCH_MIN } from './Choice'

export function Fold({ icon, title, summary, alert, children }: {
  icon: IconName; title: string; summary: string
  /** Ce qui empêche de lancer, montré à la place du résumé. */
  alert?: string
  children: ReactNode
}) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  return (
    <View style={{ borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: alert ? c.warn : c.border, backgroundColor: c.surface }}>
      <Pressable onPress={() => setOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        accessibilityLabel={`${title}. ${alert || summary}`}
        style={({ pressed }) => ({ minHeight: TOUCH_MIN + 12, flexDirection: 'row', alignItems: 'center', gap: space.md, paddingHorizontal: space.md,
          paddingVertical: space.sm, opacity: pressed ? 0.7 : 1 })}>
        <Icon name={icon} size={20} color={c.muted} />
        <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
          <Txt bold>{title}</Txt>
          {alert ? <Txt size={12} color={c.warn}>{alert}</Txt> : summary ? <Txt size={12} muted numberOfLines={2}>{summary}</Txt> : null}
        </View>
        <View style={{ transform: [{ rotate: open ? '180deg' : '0deg' }] }}><Icon name="down" size={18} color={c.muted} /></View>
      </Pressable>
      {open ? <View style={{ gap: space.lg, paddingHorizontal: space.md, paddingBottom: space.md, paddingTop: space.xs }}>{children}</View> : null}
    </View>
  )
}
