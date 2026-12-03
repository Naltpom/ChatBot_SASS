// Transport HTTP de l'app : URL de l'API, session mobile (cookie `chapote_session` d'une heure obtenu
// avec le jeton de l'appareil, voir api/src/routers/cm_mobile.py), nouvel essai après un 401,
// erreurs lisibles dans la langue de l'app. Socle commun avec le site (ApiError, lecture des erreurs, pages, corps
// JSON, en-têtes) : core/api-base.ts.
import { getLang, t } from './i18n'
import Constants from 'expo-constants'
import * as SecureStore from 'expo-secure-store'
import { sessionIsFresh } from './session-logic'
import { APP_ID, ApiError, apiErrorOf, apiHeaders, jsonInit, type Page } from '../core/api-base.ts'
import { LAUNCH_STATUS_PATH } from '../core/api-launch.ts'
export { ApiError, type Page }

export const API_URL: string = (Constants.expoConfig?.extra as { apiUrl?: string } | undefined)?.apiUrl || 'https://cm.chapote.fr'
/** Même API, servie aussi par chapote.fr. Le serveur web de cm.chapote.fr ne laisse passer qu'une partie de
 *  /api/auth/ (connexion) : le reste (double authentification, mot de passe, profil, équipes) passe par chapote.fr. */
export const MAIN_URL: string = (Constants.expoConfig?.extra as { mainApiUrl?: string } | undefined)?.mainApiUrl || 'https://chapote.fr'
export { baseFor } from './route-logic'
import { baseFor } from './route-logic'
const url = (path: string) => baseFor(path, API_URL, MAIN_URL) + path
const DEVICE_KEY = 'cm.device'

let deviceToken: string | null = (globalThis as { __CM_DEMO__?: { signedIn: boolean } }).__CM_DEMO__?.signedIn ? 'demo' : null
let session: { token: string; until: number } | null = null
let refreshing: Promise<string> | null = null
const signedOutListeners = new Set<() => void>()

export const onSignedOut = (fn: () => void) => { signedOutListeners.add(fn); return () => { signedOutListeners.delete(fn) } }
// Bêta privée ou maintenance (en-tête X-Cm-Access d'un refus, api/src/services/cm_launch.py) : la session relit l'état.
const accessListeners = new Set<(access: string) => void>()
export const onAccessChange = (fn: (access: string) => void) => { accessListeners.add(fn); return () => { accessListeners.delete(fn) } }

/** Lecture publique (sans session) : état du lancement, configuration publique (boutons de connexion). */
export async function fetchPublic<T>(path: string): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API_URL}${path}`, { credentials: 'omit', headers: apiHeaders(getLang(), APP_ID.mobile) })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) throw new ApiError(res.status, t('Erreur {status}', { status: res.status }))
  return await res.json() as T
}

/** État public du lancement (sans session) : bêta privée, maintenance et sa fin prévue. */
export const fetchLaunchStatus = <T>(): Promise<T> => fetchPublic<T>(LAUNCH_STATUS_PATH)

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
  if (sessionToken && expiresIn) session = { token: sessionToken, until: Date.now() + expiresIn * 1000 }
}

export async function forgetDevice() {
  deviceToken = null
  session = null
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
      // Pas de X-Chapote-App ici (renouvellement de la session), comme avant la mise en commun.
      headers: { 'Content-Type': 'application/json', ...apiHeaders(getLang()) },
      body: JSON.stringify({ refresh_token: deviceToken }),
    })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (res.status === 401) { await forgetDevice(); throw new ApiError(401, t('Session terminée : reconnectez-vous.')) }
  if (!res.ok) throw new ApiError(res.status, t('Erreur {status}', { status: res.status }))
  const body = await res.json() as { session: string; expires_in: number }
  session = { token: body.session, until: Date.now() + body.expires_in * 1000 }
  return body.session
}

/** Cookie de session valide (renouvelé si besoin, une seule requête à la fois). */
export async function sessionCookie(force = false): Promise<string> {
  if (!force && session && sessionIsFresh(session.until, Date.now())) return session.token
  if (!refreshing) refreshing = refresh().finally(() => { refreshing = null })
  return refreshing
}

/** En-têtes d'une requête authentifiée (aussi pour les envois de fichiers et le lecteur vidéo). */
export async function authHeaders(force = false): Promise<Record<string, string>> {
  return { Cookie: `chapote_session=${await sessionCookie(force)}`, ...apiHeaders(getLang(), APP_ID.mobile) }
}

async function readError(res: Response): Promise<ApiError> {
  let body: unknown = null
  try { body = await res.json() } catch { /* corps non JSON */ }
  // Message du serveur, sinon un repli traduit avec ses {valeurs} : lecture commune avec le site (core/api-base.ts).
  // Le message du serveur repasse par t, comme avant la mise en commun : le serveur ne traduit pas tous ses textes
  // (« Écrivez le message privé. », « Choisissez une image. »…) alors que le dictionnaire de l'app les connaît. Sans
  // effet sur un texte déjà anglais ou sur un repli déjà traduit (aucune clé ne leur correspond).
  const { message, data } = apiErrorOf(res.status, body, t)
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
      throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
    }
    if (res.status === 401 && attempt === 0 && deviceToken) continue
    if (!res.ok) {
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

/** Appel qui rend une page de résultats et le curseur de la suivante (en-tête X-Next-Cursor). */
export async function callPage<T>(path: string): Promise<Page<T>> {
  const { body, res } = await callRaw<T[]>(path)
  return { items: body, next: res.headers.get('X-Next-Cursor') }
}

/** Appel avec un corps JSON (le seul `send` de l'app : api.ts et les modules api-*.ts l'importent d'ici). */
export const send = <T>(method: string, path: string, body?: unknown) => call<T>(path, jsonInit(method, body))

/** Requête sans session (connexion). */
export async function callPublic<T>(path: string, body: unknown, include = false): Promise<T> {
  let res: Response
  try {
    res = await fetch(url(path), {
      method: 'POST', credentials: include ? 'include' : 'omit',
      headers: { 'Content-Type': 'application/json', ...apiHeaders(getLang(), APP_ID.mobile) },
      body: JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, t('Connexion impossible : vérifiez votre réseau.'))
  }
  if (!res.ok) throw await readError(res)
  return await res.json() as T
}
