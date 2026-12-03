// Web (essai v2.cm.chapote.fr) : <input type="date"> ou <input type="datetime-local"> du navigateur, à la place de
// @react-native-community/datetimepicker (sans version web) : calendrier natif du téléphone (Chrome, Safari),
// heure locale, bornes min / max. Même allure que les champs de l'app.
import { radius, useTheme } from './theme'
import type { WebDateInputProps } from './WebDateInput'
export type { WebDateInputProps } from './WebDateInput'

/** Police système, comme le texte de react-native-web (un <input> ne l'hérite pas). */
const SYSTEM_FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'
const pad = (n: number) => String(n).padStart(2, '0')
const day = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const stamp = (d: Date, mode: WebDateInputProps['mode']) => mode === 'date' ? day(d) : `${day(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`

/** « 2026-12-03 » (midi, à l'abri des changements d'heure) ou « 2026-12-03T19:30 » (heure locale) → Date. */
function parse(v: string, mode: WebDateInputProps['mode']): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?$/.exec(v)
  if (!m) return null
  const d = mode === 'date' ? new Date(+m[1], +m[2] - 1, +m[3], 12) : new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0))
  return Number.isNaN(d.getTime()) ? null : d
}

export function WebDateInput({ mode, value, onChange, min, max, disabled, label }: WebDateInputProps) {
  const { c, dark } = useTheme()
  return (
    <input type={mode === 'date' ? 'date' : 'datetime-local'} aria-label={label} disabled={disabled}
      value={value ? stamp(value, mode) : ''} min={min ? stamp(min, mode) : undefined} max={max ? stamp(max, mode) : undefined}
      onChange={e => { const d = parse(e.currentTarget.value, mode); if (d) onChange(d) }}
      style={{ alignSelf: 'flex-start', minHeight: 44, boxSizing: 'border-box', borderRadius: radius.md, border: `2px solid ${c.borderStrong}`,
        backgroundColor: c.surface, color: c.text, colorScheme: dark ? 'dark' : 'light', accentColor: c.primary,
        padding: '0 12px', fontFamily: SYSTEM_FONT, fontSize: 16, opacity: disabled ? 0.45 : 1, maxWidth: '100%' }} />
  )
}
