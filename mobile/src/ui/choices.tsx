// Contrôles de formulaire tactiles : liste dépliable, cases à cocher et boutons radio, bloc repliable.
import * as Haptics from 'expo-haptics'
import { useState, type ReactNode } from 'react'
import { Pressable, StyleSheet, View } from 'react-native'
import { t } from '../lib/i18n'
import { Icon, Txt } from './kit'
import { radius, space, useTheme } from './theme'

/** Choix dans une liste : une ligne qui se déplie (pas de fenêtre par-dessus une feuille). */
export function Select<T extends string | number>({ label, value, options, onChange, disabled, placeholder }:
  { label: string; value: T | null; options: [T, string][]; onChange: (v: T) => void; disabled?: boolean; placeholder?: string }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(false)
  const current = options.find(o => o[0] === value)?.[1] ?? placeholder ?? t('Choisir')
  return (
    <View style={{ gap: 6 }}>
      {label ? <Txt small bold>{label}</Txt> : null}
      <Pressable onPress={() => setOpen(o => !o)} disabled={disabled} accessibilityRole="button"
        accessibilityLabel={label ? t('{label} : {value}', { label, value: current }) : current} accessibilityState={{ expanded: open, disabled: !!disabled }}
        style={({ pressed }) => ({ minHeight: 48, borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth * 2, borderColor: c.borderStrong,
          backgroundColor: c.surface, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 8, opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
        <Txt style={{ flex: 1 }} numberOfLines={1}>{current}</Txt>
        <Icon name="down" size={18} color={c.muted} />
      </Pressable>
      {open ? (
        <View style={{ borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth, borderColor: c.border, backgroundColor: c.surface, overflow: 'hidden' }}>
          {options.map(([v, l], i) => (
            <Pressable key={String(v)} onPress={() => { setOpen(false); if (v !== value) onChange(v) }} accessibilityRole="radio"
              accessibilityState={{ checked: v === value }}
              style={({ pressed }) => ({ minHeight: 44, paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', gap: 8,
                borderTopWidth: i ? StyleSheet.hairlineWidth : 0, borderColor: c.border, backgroundColor: pressed ? c.surface2 : 'transparent' })}>
              <Txt style={{ flex: 1 }} bold={v === value}>{l}</Txt>
              {v === value ? <Icon name="check" size={18} color={c.primary} /> : null}
            </Pressable>
          ))}
        </View>
      ) : null}
    </View>
  )
}

/** Case ronde (choix unique) ou carrée (plusieurs choix), avec une explication facultative. */
export function Choice({ label, hint, checked, onPress, radio, disabled, left }:
  { label: string; hint?: string; checked: boolean; onPress: () => void; radio?: boolean; disabled?: boolean; left?: ReactNode }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole={radio ? 'radio' : 'checkbox'} accessibilityLabel={hint ? `${label}. ${hint}` : label}
      accessibilityState={{ checked, disabled: !!disabled }}
      style={({ pressed }) => ({ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 4, opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
      <View style={{ width: 22, height: 22, borderRadius: radio ? 11 : 6, borderWidth: 2, borderColor: checked ? c.primary : c.borderStrong,
        backgroundColor: checked && !radio ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
        {checked ? (radio ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c.primary }} />
          : <Icon name="check" size={14} color={c.onPrimary} strokeWidth={3} />) : null}
      </View>
      {left}
      <View style={{ flex: 1 }}>
        <Txt bold={!!hint}>{label}</Txt>
        {hint ? <Txt small muted>{hint}</Txt> : null}
      </View>
    </Pressable>
  )
}

/** Bloc repliable (équivalent de <details>). */
export function Fold({ title, children, defaultOpen = false }: { title: string; children: ReactNode; defaultOpen?: boolean }) {
  const { c } = useTheme()
  const [open, setOpen] = useState(defaultOpen)
  return (
    <View style={{ gap: space.sm }}>
      <Pressable onPress={() => setOpen(o => !o)} accessibilityRole="button" accessibilityState={{ expanded: open }}
        style={({ pressed }) => ({ minHeight: 44, flexDirection: 'row', alignItems: 'center', gap: 8, opacity: pressed ? 0.7 : 1 })}>
        <View style={{ transform: [{ rotate: open ? '0deg' : '-90deg' }] }}><Icon name="down" size={18} color={c.accent} /></View>
        <Txt style={{ flex: 1 }} color={c.accent}>{title}</Txt>
      </Pressable>
      {open ? children : null}
    </View>
  )
}

/** Case à cocher (ou bouton radio) tactile, 44 px au moins. */
export function Check({ label: text, checked, onChange, disabled, hint, radio }:
  { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: string; radio?: boolean }) {
  const { c } = useTheme()
  return (
    <Pressable onPress={() => { if (disabled) return; Haptics.selectionAsync().catch(() => {}); onChange(radio ? true : !checked) }} disabled={disabled}
      accessibilityRole={radio ? 'radio' : 'checkbox'} accessibilityState={{ checked, disabled: !!disabled }}
      accessibilityLabel={typeof text === 'string' ? text : undefined} accessibilityHint={hint}
      style={({ pressed }) => ({ flexDirection: 'row', alignItems: 'flex-start', gap: space.md, minHeight: 44, paddingVertical: 10, opacity: disabled ? 0.45 : pressed ? 0.7 : 1 })}>
      <View style={{ width: 22, height: 22, borderRadius: radio ? 11 : 6, marginTop: 1, borderWidth: 2, borderColor: checked ? c.primary : c.borderStrong,
        backgroundColor: checked && !radio ? c.primary : 'transparent', alignItems: 'center', justifyContent: 'center' }}>
        {checked ? (radio ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c.primary }} />
          : <Icon name="check" size={14} color={c.onPrimary} strokeWidth={3} />) : null}
      </View>
      <View style={{ flex: 1, gap: 2 }}>
        {typeof text === 'string' ? <Txt>{text}</Txt> : text}
        {hint ? <Txt small muted>{hint}</Txt> : null}
      </View>
    </Pressable>
  )
}
