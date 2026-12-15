// Pastilles d'état, interrupteur avec libellé et barres des écrans de gestion (administration, Clip Maker, Chain Maker).
import type { ReactNode } from 'react'
import { Switch, View } from 'react-native'
import { Txt } from './kit'
import { GROUP_HEX, space, useTheme } from './theme'

export type Tone = 'ok' | 'warn' | 'danger' | 'muted' | 'info' | 'purple'

export function useToneColor() {
  const { c } = useTheme()
  return (tone: Tone) => ({ ok: c.ok, warn: c.warn, danger: c.danger, muted: c.muted, info: GROUP_HEX.blue, purple: GROUP_HEX.purple }[tone])
}

/** Pastille d'état colorée (« Publiée », « Brouillon », « En cours »…). */
export function Pill({ tone = 'muted', dot, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  const color = useToneColor()(tone)
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5, alignSelf: 'flex-start', paddingHorizontal: 8, paddingVertical: 3,
      borderRadius: 999, backgroundColor: `${color}1F` }}>
      {dot ? <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: color }} /> : null}
      <Txt size={12} bold color={color} numberOfLines={1}>{children}</Txt>
    </View>
  )
}

/** Interrupteur avec libellé et explication. */
export function SwitchRow({ label, hint, value, onChange, disabled }: { label: string; hint?: string | null; value: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  const { c } = useTheme()
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 48 }}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt>{label}</Txt>
        {hint ? <Txt size={12} muted>{hint}</Txt> : null}
      </View>
      <Switch value={value} onValueChange={onChange} disabled={disabled} accessibilityLabel={label}
        trackColor={{ true: c.primary, false: c.surface3 }} thumbColor="#fff" />
    </View>
  )
}

/** Barre empilée (répartition d'un total). */
export function StackBar({ parts }: { parts: { value: number; color: string }[] }) {
  const { c } = useTheme()
  const total = parts.reduce((n, p) => n + p.value, 0)
  return (
    <View style={{ flexDirection: 'row', height: 8, borderRadius: 4, overflow: 'hidden', backgroundColor: c.surface2, gap: total ? 2 : 0 }}>
      {parts.filter(p => p.value).map((p, i) => <View key={i} style={{ flexGrow: p.value, backgroundColor: p.color }} />)}
    </View>
  )
}

/** Barre de progression fine. */
export function Bar({ value, max, color }: { value: number; max: number; color?: string }) {
  const { c } = useTheme()
  const pct = max ? Math.min(100, Math.round((value / max) * 100)) : 0
  return (
    <View style={{ height: 6, borderRadius: 3, backgroundColor: c.surface2, overflow: 'hidden' }}>
      <View style={{ width: `${pct}%`, height: '100%', backgroundColor: color || c.primary }} />
    </View>
  )
}
