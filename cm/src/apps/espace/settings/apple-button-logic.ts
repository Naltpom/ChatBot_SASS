// Sign in with Apple JS du bouton « Continuer avec Apple » : adresse du script, préparation d'une demande et lecture de
// la réponse d'Apple. Contrat avec le serveur (corps de POST /api/auth/apple, annulation) : core/sso.ts.
import { appleFullName, toHex } from '../../../core/socle/sso.ts'

const APPLE_SCRIPT_BASE = 'https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/'

/** Adresse de retour déclarée au Services ID et attendue par le serveur pour échanger le code. En fenêtre surgissante,
 *  Apple répond par postMessage à cette origine sans quitter la page : l'inscription passe par la même adresse. */
export const APPLE_REDIRECT_PATH = '/connexion'

/** Script d'Apple dans la langue du site : il traduit la fenêtre d'Apple. */
export function appleScriptUrl(lang: string): string {
  return `${APPLE_SCRIPT_BASE}${lang === 'en' ? 'en_US' : 'fr_FR'}/appleid.auth.js`
}

/** Une demande : nonce brut (envoyé à notre serveur), son SHA-256 (donné à Apple, recopié dans le jeton) et `state`
 *  (rendu tel quel par Apple). Chacun ne sert qu'une fois. */
export interface AppleRequest {
  rawNonce: string
  hashedNonce: string
  state: string
}

/** Préparée avant le clic : la fenêtre d'Apple doit s'ouvrir pendant le clic, sinon Safari la bloque, et le SHA-256
 *  est asynchrone. */
export async function prepareAppleRequest(): Promise<AppleRequest> {
  const rawNonce = toHex(crypto.getRandomValues(new Uint8Array(32)))
  const hashedNonce = toHex(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(rawNonce))))
  const state = toHex(crypto.getRandomValues(new Uint8Array(16)))
  return { rawNonce, hashedNonce, state }
}

export interface AppleInitConfig {
  clientId: string
  scope: string
  redirectURI: string
  state: string
  nonce: string
  usePopup: boolean
}

/** Réglages de `AppleID.auth.init` : fenêtre surgissante obligatoire, la redirection tomberait sur une page statique. */
export function appleInitConfig(clientId: string, origin: string, req: AppleRequest): AppleInitConfig {
  return {
    clientId, scope: 'name email', redirectURI: origin + APPLE_REDIRECT_PATH, state: req.state, nonce: req.hashedNonce,
    usePopup: true,
  }
}

export interface AppleIdAuth {
  init: (config: AppleInitConfig) => void
  signIn: () => Promise<unknown>
}

/** Ouvre la fenêtre d'Apple sans attente, à appeler dans le clic : Safari bloque une fenêtre ouverte plus tard. Une
 *  exception du script d'Apple devient un refus, pour que le bouton sorte de l'attente avec un message. */
export function startAppleSignIn(auth: AppleIdAuth, config: AppleInitConfig): Promise<unknown> {
  try {
    auth.init(config)
    return auth.signIn()
  } catch (e) {
    return Promise.reject(e)
  }
}

export interface AppleCredential {
  idToken: string
  name: string | null
  code: string | null
}

const text = (v: unknown): string => (typeof v === 'string' ? v : '')
const field = (o: unknown, key: string): unknown =>
  (o && typeof o === 'object' ? (o as Record<string, unknown>)[key] : undefined)

/** Réponse de `AppleID.auth.signIn()`, ou null si elle n'a pas de jeton ou un `state` différent de celui de la demande.
 *  Le nom n'arrive qu'à la toute première autorisation ; le code sert au serveur à révoquer l'accès chez Apple. */
export function readAppleResponse(response: unknown, expectedState: string): AppleCredential | null {
  const auth = field(response, 'authorization')
  const idToken = text(field(auth, 'id_token'))
  if (!idToken || !expectedState || text(field(auth, 'state')) !== expectedState) return null
  const name = field(field(response, 'user'), 'name')
  return {
    idToken,
    name: appleFullName(text(field(name, 'firstName')), text(field(name, 'lastName'))),
    code: text(field(auth, 'code')) || null,
  }
}

/** Bouton annoncé « en cours » (aria-busy) pendant un essai, ou tant que le script et la demande se préparent. Une
 *  erreur sans essai en cours le laisse désactivé mais pas « en cours » : un lecteur d'écran n'annonce pas d'attente
 *  sans fin quand le script d'Apple n'a pas chargé. */
export function appleButtonBusy(ready: boolean, busy: boolean, err: string): boolean {
  return busy || (!ready && !err)
}
