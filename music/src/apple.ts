// Sign in with Apple JS en fenêtre surgissante : la demande (nonce, state) est préparée avant le clic, sinon Safari
// bloque la fenêtre. Apple reçoit le SHA-256 du nonce, le serveur le nonce brut.
const SCRIPT = 'https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/'
/** Adresse de retour déclarée au Services ID ; le serveur la retrouve par l'origine de la requête. */
export const APPLE_REDIRECT_PATH = '/account'

export interface AppleRequest { rawNonce: string; hashedNonce: string; state: string }
export interface AppleCredential { idToken: string; name: string | null; code: string | null }

export const toHex = (b: Uint8Array): string => Array.from(b, x => x.toString(16).padStart(2, '0')).join('')

export async function prepareAppleRequest(): Promise<AppleRequest> {
  const rawNonce = toHex(crypto.getRandomValues(new Uint8Array(32)))
  const hashedNonce = toHex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(rawNonce))))
  return { rawNonce, hashedNonce, state: toHex(crypto.getRandomValues(new Uint8Array(16))) }
}

const field = (o: unknown, key: string): unknown => (o && typeof o === 'object' ? (o as Record<string, unknown>)[key] : undefined)
const text = (v: unknown): string => (typeof v === 'string' ? v : '')

/** Réponse d'Apple, ou null sans jeton ou avec un autre `state`. Le nom n'arrive qu'à la première autorisation. */
export function readAppleResponse(response: unknown, state: string): AppleCredential | null {
  const auth = field(response, 'authorization')
  const idToken = text(field(auth, 'id_token'))
  if (!idToken || text(field(auth, 'state')) !== state) return null
  const name = field(field(response, 'user'), 'name')
  const full = [text(field(name, 'firstName')), text(field(name, 'lastName'))].filter(Boolean).join(' ')
  return { idToken, name: full || null, code: text(field(auth, 'code')) || null }
}

/** Fermeture de la fenêtre par la personne : pas une erreur à afficher. */
export const appleCancelled = (e: unknown): boolean => text(field(e, 'error')) === 'popup_closed_by_user'

interface AppleId { auth: { init: (c: Record<string, unknown>) => void; signIn: () => Promise<unknown> } }
declare global { interface Window { AppleID?: AppleId } }

let loading: Promise<void> | null = null
export function loadApple(lang: string): Promise<void> {
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = `${SCRIPT}${lang === 'fr' ? 'fr_FR' : lang === 'es' ? 'es_ES' : lang === 'ru' ? 'ru_RU' : 'en_US'}/appleid.auth.js`
    s.async = true
    s.onload = () => resolve()
    s.onerror = () => { loading = null; reject(new Error('apple')) }
    document.head.appendChild(s)
  })
  return loading
}

/** Ouvre la fenêtre d'Apple ; à appeler pendant le clic. */
export function startApple(clientId: string, req: AppleRequest): Promise<unknown> {
  const auth = window.AppleID?.auth
  if (!auth) return Promise.reject(new Error('apple'))
  auth.init({ clientId, scope: 'name email', redirectURI: location.origin + APPLE_REDIRECT_PATH, state: req.state,
    nonce: req.hashedNonce, usePopup: true })
  return auth.signIn()
}
