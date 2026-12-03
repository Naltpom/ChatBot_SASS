// FICHIER COPIÉ depuis shared/cm-core/compose-dates.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Jour et heure de la Nouvelle publication, communs au site et à l'app : ordre des cases de date dans la langue,
// date en toutes lettres, saisie en 5 cases (DateParts des deux projets), créneaux d'un quart d'heure (choix de l'heure
// de l'app), règles d'heure trop proche (une par projet : chacun garde la sienne), compteur de la légende, titre
// proposé d'après le fichier, publications voisines du même compte. Logique pure, testée par compose-dates.test.ts.
// L'heure proposée par défaut reste celle de chaque projet (site : dans une heure au moins, au quart d'heure ; app :
// premier créneau possible).

// ——— Saisie de la date ———

export type DatePart = 'day' | 'month' | 'year' | 'hour' | 'minute'
/** Libellé de chaque case (clé française, traduite par l'écran). */
export const DATE_PART_LABEL: Record<DatePart, string> = { day: 'Jour', month: 'Mois', year: 'Année', hour: 'Heure', minute: 'Min' }

/** Ordre des champs de date dans la langue (jour/mois/année) : fr → d m y, en-US → m d y, ja → y m d. */
export function dateOrder(locale?: string): ('day' | 'month' | 'year')[] {
  try {
    const parts = new Intl.DateTimeFormat(locale, { day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(new Date(2026, 10, 25))
    const order = parts.map(p => p.type).filter((t): t is 'day' | 'month' | 'year' => t === 'day' || t === 'month' || t === 'year')
    if (order.length === 3) return order
  } catch { /* Intl incomplet */ }
  return ['day', 'month', 'year']
}

/** Les 5 cases dans l'ordre de la langue : la date, puis l'heure et les minutes. */
export const partOrder = (locale?: string): DatePart[] => [...dateOrder(locale), 'hour', 'minute']

/** Date complète en toutes lettres, dans la langue : « lundi 30 novembre 2026 à 19:10 ». */
export function longDate(d: Date, locale?: string): string {
  try {
    return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' }).format(d)
  } catch { return d.toString() }
}

/** Date construite depuis les 5 champs (null si invalide : 31 février, 25 h…). */
export function fromParts(p: { day: number; month: number; year: number; hour: number; minute: number }): Date | null {
  if ([p.day, p.month, p.year, p.hour, p.minute].some(x => !Number.isFinite(x))) return null
  const d = new Date(p.year, p.month - 1, p.day, p.hour, p.minute, 0, 0)
  if (d.getFullYear() !== p.year || d.getMonth() !== p.month - 1 || d.getDate() !== p.day || d.getHours() !== p.hour || d.getMinutes() !== p.minute) return null
  return d
}

const pad = (n: number) => String(n).padStart(2, '0')
/** Texte des 5 cases pour une date. */
export const partsOf = (d: Date): Record<DatePart, string> => ({
  day: pad(d.getDate()), month: pad(d.getMonth() + 1), year: String(d.getFullYear()), hour: pad(d.getHours()), minute: pad(d.getMinutes()),
})

/** Saisie dans une case : chiffres seulement (4 pour l'année, 2 ailleurs) ; `date` : la date lue, null si invalide. */
export function editPart(txt: Record<DatePart, string>, part: DatePart, value: string): { txt: Record<DatePart, string>; date: Date | null } {
  const next = { ...txt, [part]: value.replace(/\D/g, '').slice(0, part === 'year' ? 4 : 2) }
  return { txt: next, date: fromParts({ day: +next.day, month: +next.month, year: +next.year, hour: +next.hour, minute: +next.minute }) }
}

// ——— Créneaux et heures trop proches ———

/** Créneaux de publication : tous les quarts d'heure (00, 15, 30, 45). */
export const SLOT_MIN = 15
/** Premier créneau possible : au moins 15 minutes après maintenant, arrondi au quart d'heure suivant. */
export function earliestSlot(now = new Date()): Date {
  const d = new Date(now.getTime() + SLOT_MIN * 60e3)
  const m = d.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  if (extra || d.getSeconds() || d.getMilliseconds()) d.setMinutes(m + (extra || (d.getSeconds() || d.getMilliseconds() ? SLOT_MIN : 0)), 0, 0)
  return d
}
/** Créneaux d'un jour, à partir du premier possible si c'est aujourd'hui. */
export function daySlots(day: Date, now = new Date()): Date[] {
  const start = new Date(day); start.setHours(0, 0, 0, 0)
  const min = earliestSlot(now).getTime(), out: Date[] = []
  for (let i = 0; i < (24 * 60) / SLOT_MIN; i++) {
    const d = new Date(start); d.setMinutes(i * SLOT_MIN)
    if (d.getDate() !== start.getDate()) break        // changement d'heure : pas de créneau du lendemain
    if (d.getTime() >= min) out.push(d)
  }
  return out
}
/** Ramène une heure sur un créneau valable : quart d'heure, et pas avant le premier créneau possible. */
export function toSlot(d: Date, now = new Date()): Date {
  const x = new Date(d)
  const m = x.getMinutes(), extra = (SLOT_MIN - (m % SLOT_MIN)) % SLOT_MIN
  x.setMinutes(m + extra, 0, 0)
  const min = earliestSlot(now)
  return x.getTime() < min.getTime() ? min : x
}

/** Heure refusée : déjà passée, ou trop proche (15 minutes d'avance au minimum). Chaque projet la dit avec ses mots. */
export type TimeIssue = 'time_past' | 'time_too_close'
/** Règle de l'app (créneaux) : passée d'une minute, ou avant le premier créneau possible (à une minute près : le
 *  créneau choisi tout à l'heure reste bon le temps de valider). */
export function slotIssue(d: Date, now = Date.now()): TimeIssue | null {
  if (d.getTime() < now - 60e3) return 'time_past'
  if (d.getTime() < earliestSlot(new Date(now)).getTime() - 60e3) return 'time_too_close'
  return null
}
/** Règle du site (heure libre) : moins de 14 minutes d'avance (« au moins 15 minutes plus tard », à une minute près). */
export const leadIssue = (d: Date, now = Date.now()): TimeIssue | null => (d.getTime() < now + 14 * 60e3 ? 'time_too_close' : null)

// ——— Légende et titre ———

/** Longueur maximale de la légende commune (Instagram, TikTok : 2 200 caractères). */
export const CAPTION_MAX = 2200
/** Compteurs de la légende : caractères et hashtags. */
export const captionCount = (s: string) => ({ chars: s.length, tags: (s.match(/#/g) || []).length })
/** Titre proposé à partir du nom de fichier (sans extension, 100 caractères au plus). */
export const titleFromFile = (name: string) => name.replace(/\.[^.]+$/, '').slice(0, 100)

// ——— Publications voisines ———

/** Publication déjà prévue (ou publiée) sur un compte, vue depuis le calendrier. `title` : null si elle n'en a pas
 *  (l'écran écrit « Sans titre »). */
export interface Nearby { at: Date; title: string | null; minutes: number }

/** Pour chaque compte choisi (clé « plateforme:id ») : ses autres publications le même jour, et l'écart en minutes avec
 *  l'heure choisie. Les publications en échec ou annulées ne comptent pas. */
export function nearbyPosts(items: readonly { platform: string; account_id: number; at: string; title?: string | null; status?: string }[],
  chosen: readonly { platform: string; id: number }[], timeOf: (k: string) => Date): Record<string, Nearby[]> {
  const out: Record<string, Nearby[]> = {}
  for (const a of chosen) {
    const k = `${a.platform}:${a.id}`, t = timeOf(k)
    out[k] = items
      .filter(i => i.platform === a.platform && i.account_id === a.id && i.status !== 'failed' && i.status !== 'cancelled')
      .map(i => ({ at: new Date(i.at), title: i.title || null, minutes: Math.round(Math.abs(new Date(i.at).getTime() - t.getTime()) / 60000) }))
      .filter(x => x.at.toDateString() === t.toDateString())
      .sort((x, y) => x.at.getTime() - y.at.getTime())
  }
  return out
}

/** Comptes qui auront une autre publication à moins d'une heure de celle-ci. */
export const tooClose = (near: Record<string, Nearby[]>) => Object.keys(near).filter(k => near[k].some(x => x.minutes < 60))
