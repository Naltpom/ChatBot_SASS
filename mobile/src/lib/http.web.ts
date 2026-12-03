// Transport HTTP de l'app sur le web (essai v2.cm.chapote.fr, docs/CM_ARCHI_WEB_APP.md) : même rôle que ./http.ts,
// mais comme le site cm/ (cm/src/api.ts) : appels sur la même origine (le nginx de la v2 relaie /api comme
// cm/nginx.conf), cookie de session httpOnly posé par l'API (Domain=chapote.fr, SameSite=Lax) envoyé par le
// navigateur (credentials 'same-origin'). Pas de jeton d'appareil ni d'en-tête Cookie (interdit en navigateur),
// donc rien de secret dans le stockage du navigateur. 401 hors connexion → l'app revient à l'écran de connexion.
// Mêmes exports que ./http.ts (Metro prend ce fichier pour le web, l'app Android/iOS garde ./http.ts).
import { getLang, t } from './i18n'
import { errorMessage } from './session-logic'

/** Origine de la page (https://v2.cm.chapote.fr) : l'API est servie par le même nginx. */
export const API_URL: string = (globalThis as { location?: { origin?: string } }).location?.origin || 'https://cm.chapote.fr'
/** Sur le web, tout passe par la même origine : chapote.fr refuse les appels d'une autre origine (CORS strict) ;
 *  les routes de /api/auth/ que le nginx ne relaie pas répondent 404, comme sur le site. */
export const MAIN_URL: string = API_URL
export const baseFor = (_path: string, cmUrl: string, _mainUrl: string): string => cmUrl
const url = (path: string) => (/^https?:\/\//.test(path) ? path : API_URL + path)

/** Mêmes en-têtes que le site : `X-Chapote-App: cm` garde le comportement de l'API (garde de la bêta, appareil de
 *  confiance, activité « vu sur le site », services de l'utilisateur : une autre valeur les changerait).
 *  `X-Chapote-Client: cm-v2` (ignoré par l'API) distingue la v2 dans les journaux du nginx qui voudrait le noter. */
const webHeaders = (): Record<string, string> => ({ 'X-Chapote-App': 'cm', 'X-Chapote-Client': 'cm-v2', 'X-Chapote-Lang': getLang() })

export class ApiError extends Error {
  /** `data` : détail structuré renvoyé par l'API (ex. { code: 'account_taken', claim_token }). */
  constructor(public status: number, message: string, public data?: Record<string, any>) { super(message) }
}

// Connexion, déconnexion, relecture du compte : un 401 y est une réponse normale, pas une session perdue.
const AUTH_FLOW = /^\/api\/auth\/(?:(?:login|register|google|logout|me|password\/forgot|password\/reset)(?:\?|$)|2fa\/(?:login|passkey)\/)/

const signedOutListeners = new Set<() => void>()
export const onSignedOut = (fn: () => void) => { signedOutListeners.add(fn); return () => { signedOutListeners.delete(fn) } }
const accessListeners = new Set<(access: string) => void>()
export const onAccessChange = (fn: (access: string) => void) => { accessListeners.add(fn); return () => { accessListeners.delete(fn) } }

/** État public du lancement (sans session) : bêta privée, maintenance et sa fin prévue. */
export async function fetchLaunchStatus<T>(): Promise<T> {
  let res: Response
  try {
    res = await fetch(url('/api/cm/launch/status'), { credentials: 'same-origin', headers: webHeaders() })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) throw new ApiError(res.status, t('Erreur {status}', { status: res.status }))
  return await res.json() as T
}

// Pas d'appareil sur le web : la session est le cookie, que seul le serveur connaît (httpOnly). `loadDevice` dit
// seulement « essayer » : la session relit alors /api/auth/me, qui répond 401 sans cookie valable.
// Comme le jeton d'appareil absent en natif : après un 401 (déconnexion, cookie expiré), les appels authentifiés
// répondent 401 sans passer par le réseau ; la relecture du compte (/api/auth/me) ou une connexion réussie rouvre le
// passage. Au chargement de la page on essaie : une adresse ouverte directement (lien, rechargement) a déjà le cookie.
let active = true
const WEB = 'web'
export async function loadDevice(): Promise<string | null> { active = true; return WEB }
export const currentDevice = (): string | null => null
export async function saveDevice(_token: string, _sessionToken?: string, _expiresIn?: number) { /* rien à garder sur le web */ }

/** Session terminée (déconnexion, cookie expiré ou révoqué) : l'app oublie tout et revient à la connexion. */
export async function forgetDevice() {
  active = false
  signedOutListeners.forEach(fn => fn())
}

/** Pas de cookie lisible sur le web (httpOnly) : le navigateur l'envoie lui-même. */
export async function sessionCookie(_force = false): Promise<string> { return '' }

/** En-têtes d'une requête authentifiée (images, vidéos, envois) : sans Cookie, le navigateur le joint. */
export async function authHeaders(_force = false): Promise<Record<string, string>> {
  return webHeaders()
}

async function readError(res: Response): Promise<ApiError> {
  let body: unknown = null
  try { body = await res.json() } catch { /* corps non JSON */ }
  const { message, data } = errorMessage(res.status, body)
  return new ApiError(res.status, t(message), data)
}

const isForm = (b: unknown) => typeof FormData !== 'undefined' && b instanceof FormData

export async function callRaw<T>(path: string, init?: RequestInit): Promise<{ body: T; res: Response }> {
  const auth = AUTH_FLOW.test(path)
  if (!active && !auth) throw new ApiError(401, t('Connectez-vous.'))
  let res: Response
  try {
    res = await fetch(url(path), {
      ...init,
      credentials: 'same-origin',
      // Fichiers (FormData) : le navigateur pose lui-même l'en-tête multipart et sa limite.
      headers: { ...(isForm(init?.body) ? {} : { 'Content-Type': 'application/json' }), ...webHeaders(), ...((init?.headers as Record<string, string>) || {}) },
    })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) {
    if (res.status === 401) { if (auth) active = false; else await forgetDevice() }
    const access = res.headers.get('X-Cm-Access')
    if (access) accessListeners.forEach(fn => fn(access))
    throw await readError(res)
  }
  active = true
  return { body: await res.json() as T, res }
}

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  return (await callRaw<T>(path, init)).body
}

/** Une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export interface Page<T> { items: T[]; next: string | null }
export async function callPage<T>(path: string): Promise<Page<T>> {
  const { body, res } = await callRaw<T[]>(path)
  return { items: body, next: res.headers.get('X-Next-Cursor') }
}

/** Requête sans session (connexion) ; sur le web, le cookie posé par la réponse est gardé par le navigateur. */
export async function callPublic<T>(path: string, body: unknown, _include = false): Promise<T> {
  let res: Response
  try {
    res = await fetch(url(path), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', ...webHeaders() },
      body: JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) throw await readError(res)
  return await res.json() as T
}
