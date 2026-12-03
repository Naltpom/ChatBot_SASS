// FICHIER COPIÉ depuis shared/cm-core/dates.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Dates en heure locale, communes au site (cm/) et à l'app (mobile/) : jours du planning, valeurs de champs, temps
// d'une image de vidéo. Ne modifiez que shared/cm-core/ : `node shared/sync.mjs` recopie ce fichier dans
// cm/src/core/ et mobile/src/core/.
// Sans traduction ni locale : ce qui s'affiche dans la langue choisie est dans format.ts.

const p2 = (n: number) => String(n).padStart(2, '0')

/** Jour local (AAAA-MM-JJ) d'une date : la clé des jours du planning (pas toISOString, qui passe en UTC). */
export const dayKey = (d: Date): string => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`

/** Lundi (minuit local) de la semaine d'une date. */
export function startOfWeek(d: Date): Date {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate())
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7))
  return x
}

/** Minuit local, n jours plus tard (par le calendrier : juste aux changements d'heure, contrairement à + n × 24 h). */
export const addDays = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
export const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString()

/** Valeur d'un <input type="datetime-local"> (heure locale) pour une date. */
export const toLocalInput = (d: Date): string =>
  `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}T${p2(d.getHours())}:${p2(d.getMinutes())}`

/** Majuscule à la première lettre seulement (« Dimanche 29 nov. ») : `text-transform: capitalize` mettrait
 *  aussi « Nov. » en majuscule, alors que les mois s'écrivent en minuscules en français. */
export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** Temps d'une image de vidéo, au centième (m:ss.cc) : le choix de la miniature se règle image par image. */
export function frameTime(s: number): string {
  const m = Math.floor(s / 60), r = s - m * 60
  return `${m}:${r.toFixed(2).padStart(5, '0')}`
}
