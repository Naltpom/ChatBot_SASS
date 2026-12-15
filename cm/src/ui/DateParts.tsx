// Jour et heure en 5 listes sur une ligne, dans l'ordre de la langue, avec la date en toutes lettres au-dessus
// (même composant que l'app : mobile/src/apps/content/planning/DateParts.tsx).
import { dateLocale, dateOrder, longDate } from '../lib/dates'
import { dateFields, partOptions, withPart, type DatePart } from '../core/socle/dates.ts'
import { t } from '../lib/i18n'
import { useNow } from '../lib/hooks'

type Part = DatePart
const LABEL: Record<Part, string> = { day: 'Jour', month: 'Mois', year: 'Année', hour: 'Heure', minute: 'Min' }
const show = (p: Part, n: number) => p === 'year' ? String(n) : String(n).padStart(2, '0')

export function DateParts({ value, onChange, disabled, label, locale = dateLocale() }: {
  value: Date; onChange: (d: Date) => void; disabled?: boolean; label?: string; locale?: string
}) {
  const now = new Date(useNow(60_000))
  const options = partOptions(value, now)
  const fields = dateFields(value)
  const order: Part[] = [...dateOrder(locale), 'hour', 'minute']
  const pick = (p: Part, n: number) => {
    const d = withPart(value, p, n, now)
    if (d.getTime() !== value.getTime()) onChange(d)
  }
  return (
    <div className="col" style={{ gap: 8 }}>
      {label && <span className="small strong">{label}</span>}
      <span className="strong" aria-live="polite">{longDate(value, locale)}</span>
      <div className="dparts">
        {order.map(p => (
          <label key={p} className={`dpart dpart-${p}`}>
            <select className="select" value={fields[p]} disabled={disabled}
                    aria-label={label ? t('{label} : {part}', { label, part: t(LABEL[p]) }) : t(LABEL[p])}
                    onChange={e => pick(p, Number(e.target.value))}>
              {options[p].map(n => <option key={n} value={n}>{show(p, n)}</option>)}
            </select>
            <span className="tiny muted">{t(LABEL[p])}</span>
          </label>
        ))}
      </div>
    </div>
  )
}
