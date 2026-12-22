// Activité des membres par app : « en ligne » et « il y a … », calculés à l'affichage.
export type Activity = { app: string; platform: string; last_seen_at: string }

// Les sessions web notent leur activité toutes les 10 min, l'app Ghost Hands toutes les 5 min.
export const ONLINE_MS = 15 * 60_000

/** « 0.2.0+31 » (version de l'app à sa dernière ouverture) → « 0.2.0, build 31 ». */
export function appVersion(v: string | undefined): string | null {
  if (!v) return null
  const [name, build] = v.split('+')
  return build && build !== '0' ? `${name}, build ${build}` : name
}

export const isOnline = (a: Activity, now: number) => now - Date.parse(a.last_seen_at) < ONLINE_MS

/** « à l'instant », « il y a 3 min », « il y a 2 j », puis `null` au-delà d'une semaine (la date s'affiche). */
export function ago(iso: string, lang: string, now: number, justNow: string): string | null {
  const s = Math.max(0, (now - Date.parse(iso)) / 1000)
  if (s < 60) return justNow
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: 'auto', style: 'short' })
  if (s < 3600) return rtf.format(-Math.floor(s / 60), 'minute')
  if (s < 86400) return rtf.format(-Math.floor(s / 3600), 'hour')
  if (s < 7 * 86400) return rtf.format(-Math.floor(s / 86400), 'day')
  return null
}
