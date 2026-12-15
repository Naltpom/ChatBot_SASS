// Nouvelle publication : petites règles pures, les mêmes que l'app (mobile/src/apps/content/planning/compose.ts).

import { locale } from './i18n'

/** Locale des dates : langue affichée (réglage, ou adresse de la page), lue à chaque appel. */
export const dateLocale = (): string => locale()

/** Date complète en toutes lettres, dans la langue : « lundi 30 novembre 2026 à 19:10 ». */
export function longDate(d: Date, locale: string = dateLocale()): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d)
  } catch { return d.toString() }
}
