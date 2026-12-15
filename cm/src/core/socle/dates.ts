// FICHIER COPIÉ depuis shared/cm-core/socle/dates.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Dates en heure locale, communes au site (cm/) et à l'app (mobile/) : clés de jour, valeurs de champs, listes de
// date. Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et
// mobile/src/core/.
// Sans traduction ni locale : l'affichage dans la langue choisie reste dans chaque projet.

/** Jour local (AAAA-MM-JJ) d'une date (pas toISOString, qui passe en UTC). */
export function dayKey(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** Valeur d'un <input type="datetime-local"> (heure locale) pour une date. */
export function toLocalInput(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

export type DatePart = 'day' | 'month' | 'year' | 'hour' | 'minute'
/** Cases d'une date, de la plus large à la plus fine : chacune dépend des précédentes. */
export const DATE_PARTS: DatePart[] = ['year', 'month', 'day', 'hour', 'minute']
/** Pas des minutes proposées. */
export const MINUTE_STEP = 5
/** Avance minimale d'une date choisie, en minutes (la même que les créneaux de l'app). */
export const MIN_LEAD_MINUTES = 15
/** Une date se choisit jusqu'à la fin du jour, ce nombre de mois plus tard. */
export const HORIZON_MONTHS = 6

type Fields = Record<DatePart, number>
/** Année, mois (1 à 12), jour, heure et minute locaux d'une date. */
export const dateFields = (d: Date): Fields => ({ year: d.getFullYear(), month: d.getMonth() + 1, day: d.getDate(), hour: d.getHours(), minute: d.getMinutes() })
const dateOf = (f: Fields) => new Date(f.year, f.month - 1, f.day, f.hour, f.minute)
const daysIn = (year: number, month: number) => new Date(year, month, 0).getDate()
const range = (from: number, to: number, step = 1) => Array.from({ length: Math.floor((to - from) / step) + 1 }, (_, i) => from + i * step)

/** Premier et dernier instant proposés : dans 15 minutes arrondi au pas suivant, et le dernier pas du jour dans 6 mois. */
export function dateBounds(now: Date): { min: Date; max: Date } {
  const late = now.getSeconds() || now.getMilliseconds() ? 1 : 0
  const min = new Date(now.getFullYear(), now.getMonth(), now.getDate(), now.getHours(),
    Math.ceil((now.getMinutes() + MIN_LEAD_MINUTES + late) / MINUTE_STEP) * MINUTE_STEP)
  const end = new Date(now.getFullYear(), now.getMonth() + HORIZON_MONTHS, 1)
  const max = new Date(end.getFullYear(), end.getMonth(), Math.min(now.getDate(), daysIn(end.getFullYear(), end.getMonth() + 1)),
    23, 60 - MINUTE_STEP)
  return { min, max }
}

function spanOf(f: Fields, p: DatePart, n: number): [Date, Date] {
  const { year: y, month: m, day: d, hour: h } = f
  switch (p) {
    case 'year': return [new Date(n, 0, 1), new Date(n + 1, 0, 1)]
    case 'month': return [new Date(y, n - 1, 1), new Date(y, n, 1)]
    case 'day': return [new Date(y, m - 1, n), new Date(y, m - 1, n + 1)]
    case 'hour': return [new Date(y, m - 1, d, n), new Date(y, m - 1, d, n + 1)]
    case 'minute': return [new Date(y, m - 1, d, h, n), new Date(y, m - 1, d, h, n + MINUTE_STEP)]
  }
}

type Bounds = { min: Date; max: Date }

/** Valeur possible : elle existe (pas de 31 février ni d'heure sautée au changement d'heure) et touche la plage. */
function fits(f: Fields, p: DatePart, n: number, { min, max }: Bounds): boolean {
  const [start, end] = spanOf(f, p, n)
  return dateFields(start)[p] === n && start <= max && end > min
}

function choices(f: Fields, p: DatePart, bounds: Bounds): number[] {
  const { min, max } = bounds
  const all = p === 'year' ? range(min.getFullYear(), max.getFullYear())
    : p === 'month' ? range(1, 12)
      : p === 'day' ? range(1, daysIn(f.year, f.month))
        : p === 'hour' ? range(0, 23) : range(0, 60 - MINUTE_STEP, MINUTE_STEP)
  return all.filter(n => fits(f, p, n, bounds))
}

/** Valeurs proposées pour chaque case, selon les cases plus larges de la date ; la valeur actuelle reste toujours proposée. */
export function partOptions(value: Date, now: Date): Record<DatePart, number[]> {
  const f = dateFields(value)
  const bounds = dateBounds(now)
  const out = {} as Record<DatePart, number[]>
  for (const p of DATE_PARTS) {
    const list = choices(f, p, bounds)
    out[p] = list.includes(f[p]) ? list : [...list, f[p]].sort((a, b) => a - b)
  }
  return out
}

/**
 * Date après le choix d'une case : chaque case plus fine qui n'est plus possible (31 en février, heure passée, mois
 * au-delà de l'horizon) prend la valeur possible la plus proche ; les cases plus larges ne bougent pas, pour qu'une
 * date déjà au-delà de l'horizon garde son jour quand on change l'heure.
 */
export function withPart(value: Date, part: DatePart, n: number, now: Date): Date {
  const f = { ...dateFields(value), [part]: n }
  const bounds = dateBounds(now)
  for (const p of DATE_PARTS.slice(DATE_PARTS.indexOf(part) + 1)) {
    if (fits(f, p, f[p], bounds)) continue
    const list = choices(f, p, bounds)
    if (list.length) f[p] = list.reduce((a, b) => Math.abs(b - f[p]) < Math.abs(a - f[p]) ? b : a)
  }
  return dateOf(f)
}
