// FICHIER COPIÉ depuis shared/cm-core/sso.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Comptes Google et Apple, règles communes au site (cm/) et à l'app (mobile/) : contrat de POST /api/auth/apple,
// section « Mot de passe » selon le fournisseur du compte, anti-robot de l'inscription par e-mail. Le corps de
// POST /api/auth/apple porte le nonce brut ; le serveur le compare à l'empreinte SHA-256 qu'Apple a mise dans le jeton.

export const APPLE_LOGIN_PATH = '/api/auth/apple'

/** Champs Apple de GET /api/cm/public-config : `apple_client_ids` liste les audiences acceptées par le serveur (vide
 *  s'il n'est pas configuré), `apple_web_client_id` est le Services ID du site, ou null. */
export interface AppleConfig {
  apple_client_ids?: readonly string[] | null
  apple_web_client_id?: string | null
}

/** Réponse de GET /api/cm/public-config. `turnstile_site_key` : clé publique Turnstile de l'inscription par e-mail du
 *  site, ou null quand le serveur n'exige pas de jeton. */
export interface PublicConfig extends AppleConfig {
  google_client_id: string | null
  app_url: string
  turnstile_site_key: string | null
}

/** Anti-robot de POST /api/auth/register depuis le site (en-tête X-Chapote-App « cm ») : jeton Turnstile (null sans
 *  clé publique), champ piège resté vide (200 caractères au plus), `elapsed_ms` = temps passé sur le formulaire en
 *  millisecondes, nombre éventuellement décimal. Champ piège rempli, ou moins de 3 s : 400 `signup_rejected` ; jeton
 *  absent ou refusé quand Turnstile est configuré : 400 `captcha_failed`. */
export interface SignupGuard {
  turnstile_token: string | null
  website: string
  elapsed_ms: number
}

/** Clé publique Turnstile à afficher sur le formulaire d'inscription par e-mail, ou null : sans elle, le site n'affiche
 *  pas Turnstile et le serveur n'exige pas de jeton. */
export function turnstileSiteKey(cfg: Pick<PublicConfig, 'turnstile_site_key'> | null | undefined): string | null {
  return (cfg?.turnstile_site_key ?? '').trim() || null
}

/** Services ID du site, ou null : sans lui, le site ne montre pas le bouton Apple. */
export function appleWebClientId(cfg: AppleConfig | null | undefined): string | null {
  return (cfg?.apple_web_client_id ?? '').trim() || null
}

/** Bouton Apple de l'app : seulement si le serveur accepte les jetons émis pour son identifiant. Une préversion ou Expo
 *  Go, dont les jetons portent un autre identifiant, seraient refusées à coup sûr. */
export function appleAppEnabled(cfg: AppleConfig | null | undefined, appId: string | null | undefined): boolean {
  const id = (appId ?? '').trim()
  return !!id && (cfg?.apple_client_ids ?? []).some(c => c.trim() === id)
}

/** Octets → hexadécimal minuscule : nonce brut et son empreinte SHA-256, sous la forme que compare le serveur. */
export function toHex(bytes: Uint8Array): string {
  let s = ''
  for (const b of bytes) s += b.toString(16).padStart(2, '0')
  return s
}

/** Longueur du nom acceptée par le serveur. */
export const APPLE_NAME_MAX = 120

/** Nom qu'Apple ne donne qu'à la première autorisation : « Prénom Nom », tronqué, ou null. */
export function appleFullName(given?: string | null, family?: string | null): string | null {
  const name = [given, family].map(p => (p ?? '').trim()).filter(Boolean).join(' ')
  return name ? name.slice(0, APPLE_NAME_MAX) : null
}

export interface AppleLoginBody {
  id_token: string
  nonce: string
  name?: string
  authorization_code?: string
}

/** Corps de POST /api/auth/apple, sans les champs vides : le jeton, le nonce brut (Apple n'en a reçu que le SHA-256),
 *  le nom s'il vient d'être donné, et le code d'autorisation que le serveur échange contre un jeton révocable. */
export function appleLoginBody(idToken: string, rawNonce: string, name?: string | null,
  authorizationCode?: string | null): AppleLoginBody {
  const n = (name ?? '').trim()
  const code = (authorizationCode ?? '').trim()
  return { id_token: idToken, nonce: rawNonce, ...(n ? { name: n } : {}), ...(code ? { authorization_code: code } : {}) }
}

// Le site (Sign in with Apple JS) rejette avec `{ error }`, l'app (expo-apple-authentication) avec une erreur de `code`.
const CANCELLED = new Set(['popup_closed_by_user', 'user_cancelled_authorize', 'ERR_REQUEST_CANCELED'])

/** La personne a fermé la feuille Apple : rien à afficher. */
export function appleCancelled(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false
  const e = err as { error?: unknown; code?: unknown }
  return (typeof e.error === 'string' && CANCELLED.has(e.error)) || (typeof e.code === 'string' && CANCELLED.has(e.code))
}

/** Section « Mot de passe » selon `auth_source` de GET /api/auth/me. `form` : changer ou réinitialiser le mot de passe ;
 *  `google`, `apple` : compte sans mot de passe, dont l'API refuse le changement et n'envoie pas de lien de
 *  réinitialisation. Une valeur inconnue garde le formulaire. */
export type PasswordSection = 'form' | 'google' | 'apple'

export function passwordSection(authSource: string | null | undefined): PasswordSection {
  if (authSource === 'google' || authSource === 'apple') return authSource
  return 'form'
}
