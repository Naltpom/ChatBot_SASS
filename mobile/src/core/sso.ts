// FICHIER COPIÉ depuis shared/cm-core/sso.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Connexion par un fournisseur (Google, Apple) : règles communes au site (cm/) et à l'app (mobile/).
// « Se connecter avec Apple » : le site passe par Sign in with Apple JS, l'app iOS par expo-apple-authentication ;
// chacun tire ses octets au hasard et calcule le SHA-256 avec ses propres outils (Web Crypto, expo-crypto), mais
// le contrat avec le serveur est le même, écrit ici (serveur : api/src/services/apple_oauth.py, POST /api/auth/apple).
// Source unique : shared/cm-core/ (voir accounts.ts).

export const APPLE_LOGIN_PATH = '/api/auth/apple'

/** Champs Apple de GET /api/cm/public-config (absents d'un serveur plus ancien : pas de bouton sur le site). */
export interface AppleConfig { apple_web_client_id?: string | null; apple_client_ids?: string[] | null }

/** Identifiant de service du site, ou null : sans lui, le site ne montre pas le bouton Apple. */
export const appleWebClientId = (cfg: AppleConfig | null | undefined): string | null =>
  (cfg?.apple_web_client_id || '').trim() || null

/** Identifiant du bundle de l'app iOS (mobile/app.json → ios.bundleIdentifier), audience acceptée d'office par le
 *  serveur (APPLE_CLIENT_IDS de api/src/core/config.py). */
export const APPLE_APP_BUNDLE_ID = 'fr.chapote.cm'

/** Bouton Apple de l'app : seulement dans la vraie app (son identifiant de bundle). Expo Go, dont les jetons portent
 *  l'identifiant d'Expo, ne le montre donc pas : il échouerait à coup sûr. Ne dépend PAS de GET /api/cm/public-config :
 *  la règle 4.8 de l'App Store (Apple à côté de Google) ne doit pas tenir à un aller-retour réseau qui peut échouer ;
 *  un serveur pas encore configuré répond « non configuré », affiché comme une erreur au clic. */
export function appleAppEnabled(bundleId: string | null | undefined): boolean {
  return bundleId === APPLE_APP_BUNDLE_ID
}

/** Octets → hexadécimal minuscule : nonce brut, et son empreinte SHA-256 (la forme qu'attend le serveur). */
export function toHex(bytes: Uint8Array): string {
  let s = ''
  for (const b of bytes) s += b.toString(16).padStart(2, '0')
  return s
}

/** Nom donné par Apple à la toute première autorisation (jamais ensuite) : « Prénom Nom », ou null. */
export function appleFullName(given?: string | null, family?: string | null): string | null {
  const name = [given, family].map(p => (p || '').trim()).filter(Boolean).join(' ')
  return name ? name.slice(0, 120) : null
}

/** Corps de POST /api/auth/apple : le jeton d'Apple, le nonce BRUT (Apple n'a reçu que son SHA-256), le nom s'il
 *  vient d'être donné, et le code d'autorisation (`authorizationCode` de l'app, `authorization.code` du site) : le
 *  serveur l'échange contre un jeton qu'il révoque chez Apple quand la personne supprime son compte (exigé par Apple). */
export function appleLoginBody(idToken: string, rawNonce: string, name?: string | null, authorizationCode?: string | null):
  { id_token: string; nonce: string; name?: string; authorization_code?: string } {
  return {
    id_token: idToken, nonce: rawNonce,
    ...(name ? { name } : {}),
    ...(authorizationCode ? { authorization_code: authorizationCode } : {}),
  }
}

// Annulations : le site reçoit `{ error: 'popup_closed_by_user' | 'user_cancelled_authorize' }`, l'app une erreur de
// code `ERR_REQUEST_CANCELED`. La personne a changé d'avis : rien à afficher.
const CANCELLED = new Set(['popup_closed_by_user', 'user_cancelled_authorize', 'ERR_REQUEST_CANCELED', 'ERR_CANCELED'])

export function appleCancelled(err: unknown): boolean {
  const e = err as { error?: unknown; code?: unknown } | null | undefined
  return !!e && (CANCELLED.has(String(e.error ?? '')) || CANCELLED.has(String(e.code ?? '')))
}

/** Nom affiché du fournisseur (marque : le même dans toutes les langues). */
export const SSO_NAME = { google: 'Google', apple: 'Apple' } as const

/** Fournisseur qui gère la connexion d'un compte (`auth_source` de /api/auth/me) : ces comptes n'ont pas de mot de
 *  passe à eux. null : compte à mot de passe. */
export function ssoSource(authSource: string | null | undefined): 'google' | 'apple' | null {
  return authSource === 'google' || authSource === 'apple' ? authSource : null
}
