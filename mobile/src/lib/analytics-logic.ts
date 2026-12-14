// Mesure d'audience (PostHog), règles sans React ni module natif (testées : analytics-logic.test.ts).
// Mêmes règles que le site (cm/src/lib/analytics.ts, `cleanPath`) : jamais d'identifiant, de texte cherché ni de jeton
// dans un chemin envoyé.

/** Morceau de chemin qui est un identifiant : nombre, UUID, ou texte codé / long avec des chiffres
 *  (identifiant de conversation, de média…). */
function isId(seg: string): boolean {
  if (!seg) return false
  if (/^\d+$/.test(seg)) return true
  if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(seg)) return true
  if (seg.includes('%') || seg.includes('@')) return true
  return seg.length >= 12 && /\d/.test(seg)
}

/** Chemin d'API ou d'écran sans requête ni identifiants : /api/cm/comments/12/reply?org_id=3 → /api/cm/comments/:id/reply. */
export function cleanPath(path: string): string {
  let p = String(path || '')
  // Adresse complète (https://cm.chapote.fr/api/…) : seulement le chemin.
  p = p.replace(/^[a-z][a-z0-9+.-]*:\/\/[^/]*/i, '')
  p = p.split('?')[0].split('#')[0]
  return p.split('/').map(s => (isId(s) ? ':id' : s)).join('/') || '/'
}

/** Nom d'écran à partir des segments d'expo-router : groupes « (tabs) » et « index » retirés, segments dynamiques
 *  (« [id] », « [key] ») remplacés par :id. ['(tabs)'] → '/', ['post', '[id]'] → '/post/:id'. */
export function screenName(segments: readonly string[]): string {
  const parts = segments
    .filter(s => !!s && !/^\(.*\)$/.test(s) && s !== 'index')
    .map(s => (/^\[.*\]$/.test(s) ? ':id' : isId(s) ? ':id' : s))
  return '/' + parts.join('/')
}

/** Raison courte d'un échec (connexion d'un réseau, API) : code connu, sinon statut HTTP, sinon « reseau ». */
export function shortReason(e: unknown): string {
  const err = e as { status?: number; data?: { code?: unknown } } | null
  const code = err?.data?.code
  if (typeof code === 'string' && /^[a-z0-9_]{1,40}$/i.test(code)) return code
  if (typeof err?.status === 'number') return err.status === 0 ? 'reseau' : `http_${err.status}`
  return 'inconnue'
}

/** Réponse à compter comme erreur d'API : 5xx, ou réseau injoignable (statut 0). */
export const isApiFailure = (status: number) => status === 0 || status >= 500

/** Limite : une même clé au plus une fois par fenêtre (ms). Renvoie true si l'événement peut partir. */
export function makeThrottle(windowMs: number, max = 200) {
  const seen = new Map<string, number>()
  return (key: string, now: number): boolean => {
    const last = seen.get(key)
    if (last != null && now - last < windowMs) return false
    if (seen.size >= max) seen.clear()
    seen.set(key, now)
    return true
  }
}

/** Date ISO d'un compte (`connected_at`) postérieure au début d'une connexion (marge pour l'horloge du téléphone). */
export function connectedSince(connectedAt: string | null | undefined, startedAt: number, marginMs = 5 * 60_000): boolean {
  if (!connectedAt) return false
  const t = Date.parse(connectedAt)
  return Number.isFinite(t) && t >= startedAt - marginMs
}
