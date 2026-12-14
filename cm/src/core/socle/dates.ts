// FICHIER COPIÉ depuis shared/cm-core/socle/dates.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Dates en heure locale, communes au site (cm/) et à l'app (mobile/) : clés de jour, valeurs de champs, cases de
// saisie. Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans cm/src/core/ et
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
const pad = (n: number) => String(n).padStart(2, '0')
/** Jour, mois, année, heure et minute locaux d'une date, en texte (jour, mois, heure et minute sur 2 chiffres). */
export const partsOf = (d: Date): Record<DatePart, string> => ({
  day: pad(d.getDate()), month: pad(d.getMonth() + 1), year: String(d.getFullYear()), hour: pad(d.getHours()), minute: pad(d.getMinutes()),
})
