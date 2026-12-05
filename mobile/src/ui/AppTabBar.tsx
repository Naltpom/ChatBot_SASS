// Barre du bas commune aux apps : les entrées de `appBar` (lib/nav-logic.ts) pour l'app ouverte, avec leur pastille
// (brouillons en attente, commentaires non lus) ; l'entrée « Planifier » est le bouton « + », absent en lecture seule.
import { Pressable, StyleSheet, View } from 'react-native'
import { tabA11y, type BarEntry } from '../lib/nav-logic'
import { t } from '../lib/i18n'
import { Icon, Txt } from './kit'
import { useTheme } from './theme'

export interface AppTabBarProps {
  entries: readonly BarEntry[]
  /** Adresse de l'entrée active, null sur un écran hors de la barre. */
  active: string | null
  counts: { drafts: number; unread: number }
  canEdit: boolean
  bottomInset: number
  onOpen: (entry: BarEntry) => void
}

/** Nombre d'une pastille, plafonné à « 99+ ». */
export const countText = (n: number) => (n > 99 ? '99+' : String(n))

export function AppTabBar({ entries, active, counts, canEdit, bottomInset, onOpen }: AppTabBarProps) {
  const { c } = useTheme()
  return (
    <View accessibilityRole="tablist" style={{ flexDirection: 'row', backgroundColor: c.surface, borderTopColor: c.border, borderTopWidth: StyleSheet.hairlineWidth,
      height: 58 + bottomInset, paddingTop: 6, paddingBottom: bottomInset }}>
      {entries.map(e => {
        if (e.name === 'publish') {
          if (!canEdit) return null
          return (
            <Pressable key={e.href} onPress={() => onOpen(e)} accessibilityRole="button" accessibilityLabel={t('Nouvelle publication')}
              style={{ flex: 1, alignItems: 'center', justifyContent: 'center' }}>
              <View style={{ width: 52, height: 40, borderRadius: 14, backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
                <Icon name="plus" size={24} color={c.onPrimary} strokeWidth={2.4} />
              </View>
            </Pressable>
          )
        }
        const on = e.href === active
        const color = on ? c.primary : c.muted
        const label = t(e.label)
        const n = (e.badge && counts[e.badge]) || 0
        const phrase = tabA11y(label, e.badge, n)
        const a11y = phrase ? t(phrase.key, phrase.vars) : label
        return (
          <Pressable key={e.href} onPress={() => onOpen(e)} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={a11y}
            style={({ pressed }) => ({ flex: 1, alignItems: 'center', justifyContent: 'center', gap: 2, opacity: pressed ? 0.6 : 1 })}>
            <View>
              <Icon name={e.icon} size={24} color={color} />
              {n > 0 ? (
                <View pointerEvents="none" style={{ position: 'absolute', top: -4, left: 14, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9,
                  backgroundColor: c.primary, alignItems: 'center', justifyContent: 'center' }}>
                  <Txt size={11} bold color={c.onPrimary}>{countText(n)}</Txt>
                </View>
              ) : null}
            </View>
            <Txt size={11} bold color={color} numberOfLines={1}>{label}</Txt>
          </Pressable>
        )
      })}
    </View>
  )
}
