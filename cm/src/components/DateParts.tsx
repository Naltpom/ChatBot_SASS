// Jour et heure en 5 cases sur une ligne, dans l'ordre de la langue, avec la date en toutes lettres au-dessus
// (même composant que l'app : mobile/src/features/planning/DateParts.tsx ; saisie et ordre des cases communs :
// core/compose-dates.ts).
import { useEffect, useState } from 'react'
import { DATE_PART_LABEL as LABEL, editPart, longDate, partOrder, partsOf, type DatePart as Part } from '../core/compose-dates.ts'
import { locale as appLocale, t } from '../i18n'

export function DateParts({ value, onChange, disabled, label, locale = appLocale() }: {
  value: Date; onChange: (d: Date) => void; disabled?: boolean; label?: string; locale?: string
}) {
  const [txt, setTxt] = useState(() => partsOf(value))
  const [bad, setBad] = useState(false)
  useEffect(() => { setTxt(partsOf(value)); setBad(false) }, [value.getTime()]) // eslint-disable-line react-hooks/exhaustive-deps
  const order: Part[] = partOrder(locale)
  const edit = (p: Part, v: string) => {
    const { txt: next, date: d } = editPart(txt, p, v)
    setTxt(next)
    setBad(!d)
    if (d && d.getTime() !== value.getTime()) onChange(d)
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      {label && <span className="small strong">{label}</span>}
      <span className="strong" style={{ color: bad ? 'var(--danger)' : undefined }} aria-live="polite">{bad ? t('Date ou heure invalide') : longDate(value, locale)}</span>
      <div className="dparts">
        {order.map(p => (
          <label key={p} className={`dpart dpart-${p}`}>
            <input className="input" inputMode="numeric" value={txt[p]} maxLength={p === 'year' ? 4 : 2} disabled={disabled}
                   aria-invalid={bad} aria-label={label ? t('{label} : {part}', { label, part: t(LABEL[p]) }) : t(LABEL[p])}
                   onFocus={e => e.currentTarget.select()} onChange={e => edit(p, e.target.value)}
                   onBlur={() => { if (!bad) setTxt(partsOf(value)) }} />
            <span className="tiny muted">{t(LABEL[p])}</span>
          </label>
        ))}
      </div>
    </div>
  )
}
