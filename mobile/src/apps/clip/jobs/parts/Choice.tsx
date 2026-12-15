// Puces et segments de Clip Maker à 44 points de haut au moins (cible tactile), même dessin que ceux du kit.
import * as Haptics from 'expo-haptics'
import { Pressable, StyleSheet, View } from 'react-native'
import { Icon, Txt, type IconName } from '../../../../ui/kit'
import { radius, useTheme } from '../../../../ui/theme'

export const TOUCH_MIN = 44

/** Puce à choisir ; `count` s'affiche après le libellé (filtres avec compteur). */
export function ChoiceChip({ label, selected, onPress, icon, count, disabled, accessibilityLabel }: {
  label: string; selected?: boolean; onPress?(): void; icon?: IconName; count?: number; disabled?: boolean; accessibilityLabel?: string
}) {
  const { c } = useTheme()
  const fg = selected ? c.onInk : c.text
  return (
    <Pressable onPress={onPress} disabled={disabled || !onPress} accessibilityRole="button" accessibilityLabel={accessibilityLabel}
      accessibilityState={{ selected: !!selected, disabled: !!disabled }}
      style={({ pressed }) => ({
        minHeight: TOUCH_MIN, paddingHorizontal: 14, borderRadius: 999, flexDirection: 'row', alignItems: 'center', gap: 6,
        backgroundColor: selected ? c.ink : c.surface, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: selected ? c.ink : c.borderStrong,
        opacity: disabled ? 0.45 : pressed ? 0.7 : 1,
      })}>
      {icon ? <Icon name={icon} size={16} color={fg} /> : null}
      <Txt small bold={selected} color={fg} numberOfLines={1}>{label}</Txt>
      {count != null ? <Txt size={12} color={selected ? c.onInk : c.muted} style={{ fontVariant: ['tabular-nums'] }}>{count}</Txt> : null}
    </Pressable>
  )
}

/** Choix unique sur une ligne (onglets d'un contenu, valeurs courtes). */
export function ChoiceSeg<T extends string | number>({ value, options, onChange, label }: {
  value: T; options: [T, string][]; onChange(v: T): void; label: string
}) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label}
      style={{ flexDirection: 'row', backgroundColor: c.surface2, borderRadius: radius.md, padding: 3, gap: 3 }}>
      {options.map(([v, l]) => {
        const on = v === value
        return (
          <Pressable key={String(v)} accessibilityRole="radio" accessibilityState={{ checked: on }}
            onPress={() => { Haptics.selectionAsync().catch(() => {}); onChange(v) }}
            style={{ flex: 1, minHeight: TOUCH_MIN, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6,
              backgroundColor: on ? c.surface : 'transparent', borderWidth: on ? StyleSheet.hairlineWidth : 0, borderColor: c.border }}>
            <Txt small bold={on} color={on ? c.text : c.muted} numberOfLines={1}>{l}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}
