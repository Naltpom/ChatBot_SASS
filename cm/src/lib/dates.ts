// Nouvelle publication : petites règles pures, les mêmes que l'app (mobile/src/apps/content/planning/compose.ts).

import { locale } from './i18n'

/** Locale des dates : langue affichée (réglage, ou adresse de la page), lue à chaque appel. */
export const dateLocale = (): string => locale()

/** Ordre des champs de date dans la langue (jour/mois/année) : fr → d m y, en-US → m d y, ja → y m d. */
export function dateOrder(locale: string = dateLocale()): ('day' | 'month' | 'year')[] {
  try {
    const parts = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(new Date(2026, 10, 25))
    const order = parts.map(p => p.type).filter((t): t is 'day' | 'month' | 'year' => t === 'day' || t === 'month' || t === 'year')
    if (order.length === 3) return order
  } catch { /* Intl incomplet */ }
  return ['day', 'month', 'year']
}

/** Date complète en toutes lettres, dans la langue : « lundi 30 novembre 2026 à 19:10 ». */
export function longDate(d: Date, locale: string = dateLocale()): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d)
  } catch { return d.toString() }
}
