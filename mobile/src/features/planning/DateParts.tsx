// Jour et heure en 5 cases sur une ligne (jour, mois, année, heure, minutes), dans l'ordre de la langue
// (fr : 30 / 11 / 2026, en-US : 11 / 30 / 2026), et au-dessus la date en toutes lettres : « lundi 30 novembre 2026 à 19:10 ».
// Saisie et ordre des cases communs avec le site : core/compose-dates.ts.
import { useEffect, useState } from 'react'
import { TextInput, View } from 'react-native'
import { locale as appLocale } from '../../lib/locale'
import { t } from '../../lib/i18n'
import { Row, Txt } from '../../ui/kit'
import { radius, useTheme } from '../../ui/theme'
import { DATE_PART_LABEL as LABEL, editPart, longDate, partOrder, partsOf, type DatePart as Part } from '../../core/compose-dates.ts'

export function DateParts({ value, onChange, disabled, label, locale = appLocale() }: {
  value: Date; onChange: (d: Date) => void; disabled?: boolean; label?: string; locale?: string
}) {
  const { c } = useTheme()
  const [txt, setTxt] = useState(() => partsOf(value))
  const [bad, setBad] = useState(false)
  // Valeur changée de l'extérieur (brouillon repris, autre compte) : les cases suivent.
  useEffect(() => { setTxt(partsOf(value)); setBad(false) }, [value.getTime()]) // eslint-disable-line react-hooks/exhaustive-deps
  const order: Part[] = partOrder(locale)
  const edit = (p: Part, v: string) => {
    const { txt: next, date: d } = editPart(txt, p, v)
    setTxt(next)
    setBad(!d)
    if (d && d.getTime() !== value.getTime()) onChange(d)
  }
  const blur = () => { if (!bad) setTxt(partsOf(value)) }
  return (
    <View style={{ gap: 8, opacity: disabled ? 0.45 : 1 }}>
      {label ? <Txt small bold>{label}</Txt> : null}
      <Txt bold color={bad ? c.danger : c.text}>{bad ? t('Date ou heure invalide') : longDate(value, locale)}</Txt>
      <Row gap={6} style={{ alignItems: 'flex-start' }}>
        {order.map(p => (
          <View key={p} style={{ flex: p === 'year' ? 1.5 : 1, gap: 4, marginLeft: p === 'hour' ? 8 : 0 }}>
            <TextInput value={txt[p]} onChangeText={v => edit(p, v)} onBlur={blur} editable={!disabled}
              keyboardType="number-pad" maxLength={p === 'year' ? 4 : 2} selectTextOnFocus
              accessibilityLabel={label ? t('{label} : {part}', { label, part: t(LABEL[p]) }) : t(LABEL[p])}
              style={{ minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: bad ? c.danger : c.borderStrong,
                backgroundColor: c.surface, color: c.text, fontSize: 18, fontWeight: '600', textAlign: 'center', fontVariant: ['tabular-nums'] }} />
            <Txt size={11} muted center>{t(LABEL[p])}</Txt>
          </View>
        ))}
      </Row>
    </View>
  )
}
