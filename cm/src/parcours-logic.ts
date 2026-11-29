// Logique pure des parcours d'inscription (testée : parcours-logic.test.ts) : compte à rebours, heure proposée,
// heure trop proche, mémoire de l'expiration dans l'onglet.

/** Temps restant jusqu'à `deadline` (ISO), corrigé du décalage d'horloge mesuré au chargement (`skewMs` =
 *  heure du serveur − heure de l'appareil). */
export function remaining(deadline: string | null | undefined, now: number, skewMs = 0) {
  const end = deadline ? Date.parse(deadline) : NaN
  if (Number.isNaN(end)) return { ms: 0, minutes: 0, seconds: 0, expired: false, known: false, label: '' }
  const ms = Math.max(0, end - (now + skewMs))
  const total = Math.ceil(ms / 1000)
  const minutes = Math.floor(total / 60), seconds = total % 60
  return { ms, minutes, seconds, expired: ms <= 0, known: true, label: `${minutes}:${String(seconds).padStart(2, '0')}` }
}

/** Décalage d'horloge : heure du serveur (ISO) − heure de l'appareil au moment de la réponse. */
export function clockSkew(serverNow: string | null | undefined, deviceNow: number): number {
  const s = serverNow ? Date.parse(serverNow) : NaN
  return Number.isNaN(s) ? 0 : s - deviceNow
}

/** Heure proposée : au moins `leadMin` minutes plus tard (et une heure par défaut), au quart d'heure suivant. */
export function defaultPlannedAt(now: number, leadMin: number): Date {
  const d = new Date(now + Math.max(60, leadMin + 15) * 60_000)
  d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0)
  return d
}

/** Vrai si l'heure choisie est trop proche (moins de `leadMin` minutes). */
export function tooSoon(at: Date, now: number, leadMin: number): boolean {
  return leadMin > 0 && at.getTime() < now + leadMin * 60_000
}

/** Minutes annoncées dans le bandeau (« Il vous reste N minutes ») : celles qui restent, arrondies au-dessus, sans
 *  dépasser la durée laissée (`windowMin`). 1 ou moins : « moins d’une minute ». */
export function minutesLeft(ms: number, windowMin: number): number {
  return Math.min(Math.max(windowMin, 1), Math.ceil(Math.max(0, ms) / 60_000))
}

/** Ton du compte à rebours : normal, puis urgent à moins de 3 minutes. */
export const urgency = (ms: number): 'ok' | 'urgent' => (ms < 3 * 60_000 ? 'urgent' : 'ok')

// Onglet encore ouvert quand le temps est écoulé : la session disparaît avec le compte (le site repasse en
// visiteur) ; on garde ici de quoi montrer « Le temps est écoulé » jusqu'à « Recommencer ».
const EXPIRED_KEY = 'cm.parcours.expired'
export function markExpired(journey: string) {
  try { sessionStorage.setItem(EXPIRED_KEY, journey) } catch { /* stockage indisponible */ }
}
export function expiredJourney(): string | null {
  try { return sessionStorage.getItem(EXPIRED_KEY) } catch { return null }
}
export function clearExpired() {
  try { sessionStorage.removeItem(EXPIRED_KEY) } catch { /* stockage indisponible */ }
}
