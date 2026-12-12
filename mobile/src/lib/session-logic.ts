// Logique pure (testée sans téléphone) : fraîcheur de la session, message d'erreur de l'API.

/** La session reste utilisable jusqu'à 60 s avant son expiration. */
export const sessionIsFresh = (until: number, now: number) => until - now > 60_000

/** Message, statut HTTP et code d'une erreur attrapée. Sans `instanceof` : une erreur levée par un module natif ou un
 *  objet simple se lit comme une `Error`. */
export function errorInfo(e: unknown): { message?: string; status?: number; code?: unknown } {
  if (typeof e !== 'function' && (typeof e !== 'object' || e === null)) return {}
  const message = 'message' in e ? e.message : undefined
  const status = 'status' in e ? e.status : undefined
  return {
    message: typeof message === 'string' ? message : undefined,
    status: typeof status === 'number' ? status : undefined,
    code: 'code' in e ? e.code : undefined,
  }
}

export function errorMessage(status: number, body: unknown): { message: string; data?: Record<string, unknown> } {
  let message = `Erreur ${status}`
  let data: Record<string, unknown> | undefined
  const b = typeof body === 'object' && body !== null ? body : null
  const d = b && 'detail' in b ? b.detail : undefined
  if (typeof d === 'string') message = d
  else if (d && typeof d === 'object' && !Array.isArray(d) && 'message' in d && typeof d.message === 'string' && d.message) { message = d.message; data = d }
  else if (Array.isArray(d) && d[0]?.msg) message = 'Champ invalide : ' + d[0].msg
  else if (b && 'message' in b && typeof b.message === 'string') message = b.message
  else if (status === 0) message = 'Connexion impossible : vérifiez votre réseau.'
  else if (status === 429) message = 'Trop de tentatives : réessayez dans un moment.'
  else if (status >= 500) message = 'Le serveur ne répond pas : réessayez dans un moment.'
  return { message, data }
}

/** Liaison par le navigateur autorisée, mais le retour automatique a échoué : l'API attend le code affiché par la
 *  page (403 `pair_required`), ou en a reçu un faux (`pair_wrong`). */
export function pairCodeAsked(e: unknown): boolean {
  if (typeof e !== 'object' || e === null || !('data' in e)) return false
  const data = e.data
  return typeof data === 'object' && data !== null && 'code' in data && data.code === 'pair_required'
}

/** Code de liaison tel que tapé (minuscules, espaces, tiret) → 6 caractères de la page. */
export const normalizePair = (raw: string): string => raw.replaceAll(/[\s-]/g, '').toUpperCase().slice(0, 6)

/** base64url sans « = » (PKCE). */
export function base64url(bytes: Uint8Array): string {
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'
  let out = ''
  let i = 0
  for (; i + 2 < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2]
    out += chars[(n >> 18) & 63] + chars[(n >> 12) & 63] + chars[(n >> 6) & 63] + chars[n & 63]
  }
  const rest = bytes.length - i
  if (rest === 1) {
    const n = bytes[i] << 16
    out += chars[(n >> 18) & 63] + chars[(n >> 12) & 63]
  } else if (rest === 2) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8)
    out += chars[(n >> 18) & 63] + chars[(n >> 12) & 63] + chars[(n >> 6) & 63]
  }
  return out
}

export const PREVIEW_APP_ID = 'fr.chapote.cm.preview'

/** Vrai pour la préversion installable à côté de la production. Lu sur l'identifiant natif de la build, pas sur
 *  `Constants.expoConfig` : une mise à jour publiée sans APP_VARIANT=preview y apporterait la config de production. */
export const isPreviewBuild = (applicationId: string | null | undefined) => applicationId === PREVIEW_APP_ID

/** Lien de retour vers la build installée (`<schéma>://<chemin>`) : le retour ouvre l'app qui l'a demandé. Expo Go,
 *  web et identifiant inconnu : schéma de production. */
export function appReturnUrl(applicationId: string | null | undefined, path: string): string {
  return `${isPreviewBuild(applicationId) ? 'chapotecmpreview' : 'chapotecm'}://${path}`
}

/** Lit `code` et `state` d'un lien de retour (<schéma>://auth?code=…&state=…). */
export function parseReturn(url: string): { code: string | null; state: string | null } {
  const q = url.includes('?') ? url.slice(url.indexOf('?') + 1).split('#')[0] : ''
  const params: Record<string, string> = {}
  for (const part of q.split('&')) {
    if (!part) continue
    const [k, v = ''] = part.split('=')
    try { params[decodeURIComponent(k)] = decodeURIComponent(v.replaceAll('+', ' ')) } catch { /* lien abîmé */ }
  }
  return { code: params.code ?? null, state: params.state ?? null }
}

/** Réponse de connexion qui demande le code de double authentification (une réponse « connecté » contient
 *  aussi `twofa_required: false` : ne pas se fier à la seule présence du champ). */
export function isChallenge(r: unknown): r is { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } } {
  const x = r as { twofa_required?: unknown; challenge?: unknown } | null
  return !!x && x.twofa_required === true && typeof x.challenge === 'string'
}

/** Sélection gardée avant la fusion du 01/12/2026 : `org:N/group:G` devient `group:G` (le groupe choisi reste),
 *  `perso` et `org:N` deviennent « Tous ». */
export function normalizeSel(v: unknown[]): string[] {
  const out: string[] = []
  for (const x of v) {
    if (typeof x !== 'string') continue
    const g = /(?:^|\/)group:(\d{1,10})$/.exec(x)
    const tok = g ? `group:${g[1]}` : x === 'perso' || x.startsWith('org:') ? 'all' : x
    if (!out.includes(tok)) out.push(tok)
  }
  const kept = out.length > 1 ? out.filter(x => x !== 'all') : out
  return kept.length ? kept : ['all']
}

/** Tiroir des écritures (bibliothèque, mots-clés, Drive…) pour la sélection affichée : celui du compte ou des groupes
 *  choisis s'ils sont tous dans un même tiroir, sinon le mien (null). Un compte ou un groupe inconnu compte pour le mien. */
export function selectionDrawer(sel: string[], accounts: { platform: string; id: number; org_id?: number | null }[],
  groups: { id: number; org_id?: number | null }[]): number | null {
  const orgs = new Set<number | null>()
  for (const tok of sel) {
    if (tok.startsWith('acc:')) {
      const a = accounts.find(x => `acc:${x.platform}:${x.id}` === tok)
      orgs.add(a ? a.org_id ?? null : null)
    } else if (tok.startsWith('group:')) {
      const g = groups.find(x => `group:${x.id}` === tok)
      orgs.add(g ? g.org_id ?? null : null)
    } else orgs.add(null)
  }
  return orgs.size === 1 ? [...orgs][0] : null
}
