// Jour et heure en 5 cases sur une ligne (jour, mois, année, heure, minutes), dans l'ordre de la langue
// (fr : 30 / 11 / 2026, en-US : 11 / 30 / 2026), et au-dessus la date en toutes lettres : « lundi 30 novembre 2026 à 19:10 ».
// Toucher une case déplie ses valeurs possibles sous la ligne (pas de fenêtre par-dessus une feuille).
import { useState } from 'react'
import { Pressable, View } from 'react-native'
import { dateFields, partOptions, withPart, type DatePart } from '../../../core/socle/dates.ts'
import { locale as appLocale } from '../../../lib/locale'
import { t } from '../../../lib/i18n'
import { Row, Txt } from '../../../ui/kit'
import { radius, useTheme } from '../../../ui/theme'
import { dateOrder, longDate } from './compose'
import { useNow } from './ui'

type Part = DatePart
const LABEL: Record<Part, string> = { day: 'Jour', month: 'Mois', year: 'Année', hour: 'Heure', minute: 'Min' }
const show = (p: Part, n: number) => p === 'year' ? String(n) : String(n).padStart(2, '0')

export function DateParts({ value, onChange, disabled, label, locale = appLocale() }: {
  value: Date; onChange: (d: Date) => void; disabled?: boolean; label?: string; locale?: string
}) {
  const { c } = useTheme()
  const [open, setOpen] = useState<Part | null>(null)
  const now = useNow()
  const options = partOptions(value, now)
  const fields = dateFields(value)
  const order: Part[] = [...dateOrder(locale), 'hour', 'minute']
  const partLabel = (p: Part) => label ? t('{label} : {part}', { label, part: t(LABEL[p]) }) : t(LABEL[p])
  const pick = (p: Part, n: number) => {
    setOpen(null)
    const d = withPart(value, p, n, now)
    if (d.getTime() !== value.getTime()) onChange(d)
  }
  return (
    <View style={{ gap: 8, opacity: disabled ? 0.45 : 1 }}>
      {label ? <Txt small bold>{label}</Txt> : null}
      <Txt bold>{longDate(value, locale)}</Txt>
      <Row gap={6} style={{ alignItems: 'flex-start' }}>
        {order.map(p => (
          <View key={p} style={{ flex: p === 'year' ? 1.5 : 1, gap: 4, marginLeft: p === 'hour' ? 8 : 0 }}>
            <Pressable onPress={() => setOpen(o => o === p ? null : p)} disabled={disabled} accessibilityRole="button"
              accessibilityLabel={t('{label} : {value}', { label: partLabel(p), value: show(p, fields[p]) })}
              accessibilityState={{ expanded: open === p, disabled: !!disabled }}
              style={({ pressed }) => ({ minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: open === p ? c.primary : c.borderStrong,
                backgroundColor: c.surface, alignItems: 'center', justifyContent: 'center', opacity: pressed ? 0.7 : 1 })}>
              <Txt size={18} bold style={{ fontVariant: ['tabular-nums'] }}>{show(p, fields[p])}</Txt>
            </Pressable>
            <Txt size={11} muted center>{t(LABEL[p])}</Txt>
          </View>
        ))}
      </Row>
      {open && !disabled ? (
        <View accessibilityRole="radiogroup" accessibilityLabel={partLabel(open)} style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
          {options[open].map(n => {
            const on = n === fields[open]
            return (
              <Pressable key={n} onPress={() => pick(open, n)} disabled={disabled} accessibilityRole="radio" accessibilityState={{ checked: on }}
                style={({ pressed }) => ({ minWidth: open === 'year' ? 72 : 48, minHeight: 44, paddingHorizontal: 6, borderRadius: radius.md,
                  alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: on ? c.primary : c.border,
                  backgroundColor: on ? c.primary : pressed ? c.surface2 : c.surface })}>
                <Txt bold={on} color={on ? c.onPrimary : c.text} style={{ fontVariant: ['tabular-nums'] }}>{show(open, n)}</Txt>
              </Pressable>
            )
          })}
        </View>
      ) : null}
    </View>
  )
}
