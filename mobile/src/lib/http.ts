// Transport HTTP de l'app : URL de l'API, session mobile (cookie `chapote_session` d'une heure obtenu
// avec le jeton de l'appareil, voir api/src/cm/apps/espace/mobile/router.py), nouvel essai après un 401,
// erreurs lisibles en français.
import { getLang, t } from './i18n'
import Constants from 'expo-constants'
import * as SecureStore from 'expo-secure-store'
import { errorMessage, sessionIsFresh } from './session-logic'
import { erreurApi } from './analytics'
import { sessionStore } from './session-events'
import { PLATFORMS_HEADER, PLATFORMS_HEADER_VALUE } from '../core/socle/platforms.ts'
import { STATUSES_HEADER, STATUSES_HEADER_VALUE } from '../core/socle/networks.ts'

export const API_URL: string = (Constants.expoConfig?.extra as { apiUrl?: string } | undefined)?.apiUrl || 'https://cm.chapote.fr'
/** Même API, servie aussi par chapote.fr. Le serveur web de cm.chapote.fr ne laisse passer qu'une partie de
 *  /api/auth/ (connexion) : le reste (double authentification, mot de passe, profil, équipes) passe par chapote.fr. */
export const MAIN_URL: string = (Constants.expoConfig?.extra as { mainApiUrl?: string } | undefined)?.mainApiUrl || 'https://chapote.fr'
export { baseFor } from './route-logic'
import { baseFor } from './route-logic'
const url = (path: string) => baseFor(path, API_URL, MAIN_URL) + path
const DEVICE_KEY = 'cm.device'
/** Identité de l'app pour l'API, avec les plateformes que cette version sait afficher (l'API lui cache les autres) et
 *  les états de cible ajoutés qu'elle sait afficher. */
const APP_HEADERS = { 'X-Chapote-App': 'cm-mobile', [PLATFORMS_HEADER]: PLATFORMS_HEADER_VALUE, [STATUSES_HEADER]: STATUSES_HEADER_VALUE }

export type ApiErrorData = { code?: string; message?: string; claim_token?: string; [key: string]: unknown }

export class ApiError extends Error {
  /** `data` : détail structuré renvoyé par l'API (ex. { code: 'account_taken', claim_token }). */
  constructor(public status: number, message: string, public data?: ApiErrorData) { super(message) }
}

let deviceToken: string | null = (globalThis as { __CM_DEMO__?: { signedIn: boolean } }).__CM_DEMO__?.signedIn ? 'demo' : null
const session = sessionStore()
let refreshing: Promise<string> | null = null
const signedOutListeners = new Set<() => void>()

export const onSignedOut = (fn: () => void) => { signedOutListeners.add(fn); return () => { signedOutListeners.delete(fn) } }
/** Nouvelle session (renouvelée ou re-vérifiée) : les en-têtes déjà remis (lecteur vidéo, page web) sont à refaire. */
export const onSessionChange = (fn: () => void) => session.onChange(fn)
/** Fin de la session courante (ms depuis l'epoch), null sans session. */
export const sessionExpiresAt = (): number | null => session.expiresAt()
// Bêta privée ou maintenance (en-tête X-Cm-Access d'un refus, api/src/services/cm_launch.py) : la session relit l'état.
const accessListeners = new Set<(access: string) => void>()
export const onAccessChange = (fn: (access: string) => void) => { accessListeners.add(fn); return () => { accessListeners.delete(fn) } }

/** GET sans session (écran de connexion, avant que l'appareil ait un jeton) : call en exigerait une. */
export async function getPublic<T>(path: string): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, { credentials: 'omit', headers: { ...APP_HEADERS, 'X-Chapote-Lang': getLang() } })
  } catch {
    erreurApi(path, 0)
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) { erreurApi(path, res.status); throw new ApiError(res.status, t('Erreur {status}', { status: res.status })) }
  return await res.json() as T
}

/** État public du lancement (sans session) : bêta privée, maintenance et sa fin prévue. */
export const fetchLaunchStatus = <T>(): Promise<T> => getPublic<T>('/api/cm/launch/status')

export async function loadDevice(): Promise<string | null> {
  // Version web de démonstration (captures d'écran) : voir ./demo.web.ts.
  const demo = (globalThis as { __CM_DEMO__?: { signedIn: boolean } }).__CM_DEMO__
  if (demo) { deviceToken = demo.signedIn ? 'demo' : null; return deviceToken }
  deviceToken = await SecureStore.getItemAsync(DEVICE_KEY).catch(() => null)
  return deviceToken
}
export const currentDevice = () => deviceToken

export async function saveDevice(token: string, sessionToken?: string, expiresIn?: number) {
  deviceToken = token
  await SecureStore.setItemAsync(DEVICE_KEY, token)
  if (sessionToken && expiresIn) session.set(sessionToken, expiresIn)
}

export async function forgetDevice() {
  deviceToken = null
  session.set(null)
  await SecureStore.deleteItemAsync(DEVICE_KEY).catch(() => {})
  signedOutListeners.forEach(fn => fn())
}

async function refresh(): Promise<string> {
  if (!deviceToken && (globalThis as { __CM_DEMO__?: { signedIn: boolean } }).__CM_DEMO__?.signedIn) deviceToken = 'demo'
  if (!deviceToken) throw new ApiError(401, t('Connectez-vous.'))
  let res: Response
  try {
    res = await fetch(`${API_URL}/api/cm/mobile/refresh`, {
      method: 'POST', credentials: 'omit',
      headers: { 'Content-Type': 'application/json', 'X-Chapote-Lang': getLang() },
      body: JSON.stringify({ refresh_token: deviceToken }),
    })
  } catch {
    erreurApi('/api/cm/mobile/refresh', 0)
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401) { await forgetDevice(); throw new ApiError(401, t('Session terminée : reconnectez-vous.')) }
  if (!res.ok) { erreurApi('/api/cm/mobile/refresh', res.status); throw new ApiError(res.status, t('Erreur {status}', { status: res.status })) }
  const body = await res.json() as { session: string; expires_in: number }
  session.renew(body.session, body.expires_in)
  return body.session
}

/** Session re-vérifiée par le second facteur (administration : POST /api/cm/mobile/step-up) : elle remplace la
 *  session courante jusqu'à son expiration ; le renouvellement suivant rend une session ordinaire. */
export function setVerifiedSession(token: string, expiresIn: number) {
  session.renew(token, expiresIn)
}

/** Cookie de session valide (renouvelé si besoin, une seule requête à la fois). */
export async function sessionCookie(force = false): Promise<string> {
  const s = session.get()
  if (!force && s && sessionIsFresh(s.until, Date.now())) return s.token
  if (!refreshing) refreshing = refresh().finally(() => { refreshing = null })
  return refreshing
}

/** En-têtes d'une requête authentifiée (aussi pour les envois de fichiers et le lecteur vidéo). */
export async function authHeaders(force = false): Promise<Record<string, string>> {
  return { Cookie: `chapote_session=${await sessionCookie(force)}`, ...APP_HEADERS, 'X-Chapote-Lang': getLang() }
}

async function readError(res: Response): Promise<ApiError> {
  let body: unknown = null
  try { body = await res.json() } catch { /* corps non JSON */ }
  const { message, data } = errorMessage(res.status, body)
  // Messages de repli (en français, session-logic) : traduits ici ; ceux du serveur arrivent déjà dans la langue.
  return new ApiError(res.status, t(message), data)
}

export async function callRaw<T>(path: string, init?: RequestInit): Promise<{ body: T; res: Response }> {
  for (let attempt = 0; ; attempt++) {
    let res: Response
    try {
      res = await fetch(url(path), {
        ...init,
        credentials: 'omit',
        headers: { 'Content-Type': 'application/json', ...(await authHeaders(attempt > 0)), ...((init?.headers as Record<string, string>) || {}) },
      })
    } catch (e) {
      if (e instanceof ApiError) throw e
      erreurApi(path, 0)
      throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
    }
    if (res.status === 401 && attempt === 0 && deviceToken) continue
    if (!res.ok) {
      // Mesure d'audience : 5xx et réseau seulement, chemin sans requête ni identifiant (lib/analytics.ts).
      erreurApi(path, res.status)
      const access = res.headers.get('X-Cm-Access')
      if (access) accessListeners.forEach(fn => fn(access))
      throw await readError(res)
    }
    return { body: await res.json() as T, res }
  }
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

/** Requête sans session (connexion). */
export async function callPublic<T>(path: string, body: unknown, include = false): Promise<T> {
  let res: Response
  try {
    res = await fetch(url(path), {
      method: 'POST', credentials: include ? 'include' : 'omit',
      headers: { 'Content-Type': 'application/json', ...APP_HEADERS, 'X-Chapote-Lang': getLang() },
      body: JSON.stringify(body),
    })
  } catch {
    erreurApi(path, 0)
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) { erreurApi(path, res.status); throw await readError(res) }
  return await res.json() as T
}
