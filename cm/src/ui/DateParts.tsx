// Jour et heure en 5 cases sur une ligne, dans l'ordre de la langue, avec la date en toutes lettres au-dessus
// (même composant que l'app : mobile/src/apps/content/planning/DateParts.tsx).
import { useState } from 'react'
import { dateLocale, dateOrder, fromParts, longDate } from '../lib/dates'
import { partsOf, type DatePart } from '../core/socle/dates.ts'
import { t } from '../lib/i18n'
import { useChanged } from '../lib/hooks'

type Part = DatePart
const LABEL: Record<Part, string> = { day: 'Jour', month: 'Mois', year: 'Année', hour: 'Heure', minute: 'Min' }

export function DateParts({ value, onChange, disabled, label, locale = dateLocale() }: {
  value: Date; onChange: (d: Date) => void; disabled?: boolean; label?: string; locale?: string
}) {
  const [txt, setTxt] = useState(() => partsOf(value))
  const [bad, setBad] = useState(false)
  const timeChanged = useChanged(value.getTime())
  if (timeChanged) { setTxt(partsOf(value)); setBad(false) }
  const order: Part[] = [...dateOrder(locale), 'hour', 'minute']
  const edit = (p: Part, v: string) => {
    const next = { ...txt, [p]: v.replaceAll(/\D/g, '').slice(0, p === 'year' ? 4 : 2) }
    setTxt(next)
    const d = fromParts({ day: +next.day, month: +next.month, year: +next.year, hour: +next.hour, minute: +next.minute })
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
