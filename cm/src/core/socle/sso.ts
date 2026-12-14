// FICHIER COPIÉ depuis shared/cm-core/socle/sso.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Comptes Google et Apple, règles communes au site (cm/) et à l'app (mobile/) : contrat de POST /api/auth/apple,
// section « Mot de passe » selon le fournisseur du compte, anti-robot et contexte de l'inscription. Le corps de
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

/** Page d'où part la création du compte : formulaire d'inscription du site, page de connexion du site (bouton ou
 *  One Tap de Google, bouton Apple), app mobile. */
export type SignupOrigin = 'register' | 'login' | 'mobile'

/** Contexte joint à la création d'un compte (POST /api/auth/register, /google, /apple) pour le relevé anti-fraude :
 *  fuseau IANA de l'appareil, langues préférées, page d'origine, `select_by` rendu par Google Identity Services sur le
 *  site. Aucune empreinte de l'appareil. */
export interface SignupContext {
  tz?: string
  langs?: string[]
  origin: SignupOrigin
  select_by?: string
}

/** Bornes du contexte, appliquées aussi par le serveur. */
export const SIGNUP_TZ_MAX = 64
export const SIGNUP_LANGS_MAX = 5
export const SIGNUP_LANG_MAX = 35
export const SIGNUP_SELECT_BY_MAX = 32
/** Longueur maximale d'un jeton Turnstile accepté par l'API. */
export const TURNSTILE_TOKEN_MAX = 4000

/** Contexte d'inscription borné : fuseau ou `select_by` vides ou trop longs omis ; langues sans vides, sans doublons
 *  ni valeurs trop longues, les SIGNUP_LANGS_MAX premières. */
export function signupContext(origin: SignupOrigin, input: {
  tz?: string | null
  langs?: readonly (string | null | undefined)[] | null
  selectBy?: string | null
} = {}): SignupContext {
  const tz = (input.tz ?? '').trim()
  const selectBy = (input.selectBy ?? '').trim()
  const langs: string[] = []
  for (const raw of input.langs ?? []) {
    const lang = (raw ?? '').trim()
    if (lang && lang.length <= SIGNUP_LANG_MAX && !langs.includes(lang)) langs.push(lang)
    if (langs.length === SIGNUP_LANGS_MAX) break
  }
  return {
    origin,
    ...(tz && tz.length <= SIGNUP_TZ_MAX ? { tz } : {}),
    ...(langs.length ? { langs } : {}),
    ...(selectBy && selectBy.length <= SIGNUP_SELECT_BY_MAX ? { select_by: selectBy } : {}),
  }
}

/** Anti-robot de POST /api/auth/register : jeton Turnstile (null sans clé publique), champ piège resté vide
 *  (200 caractères au plus), `elapsed_ms` = temps passé sur le formulaire en millisecondes, nombre éventuellement
 *  décimal, et contexte d'inscription. Le serveur applique la garde selon l'en-tête X-Chapote-App : en mode
 *  « enforce » (site cm), champ piège rempli ou moins de 3 s : 400 `signup_rejected`, jeton absent ou refusé quand
 *  Turnstile est configuré : 400 `captcha_failed` ; en mode « observe », l'inscription passe et le refus est noté. */
export interface SignupGuard {
  turnstile_token: string | null
  website: string
  elapsed_ms: number
  context?: SignupContext
}

/** Champs facultatifs de POST /api/auth/google et /apple à la création d'un compte : contexte d'inscription et jeton
 *  Turnstile du site s'il est prêt. Le jeton est vérifié et noté, jamais bloquant. */
export interface SsoExtras {
  context?: SignupContext
  turnstile_token?: string
}

/** Champs facultatifs à joindre au corps Google ou Apple, sans les vides ni un jeton trop long. */
export function ssoExtras(extras?: { context?: SignupContext | null; turnstile_token?: string | null } | null): SsoExtras {
  const token = (extras?.turnstile_token ?? '').trim()
  const kept = token && token.length <= TURNSTILE_TOKEN_MAX ? { turnstile_token: token } : {}
  return { ...(extras?.context ? { context: extras.context } : {}), ...kept }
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

export interface AppleLoginBody extends SsoExtras {
  id_token: string
  nonce: string
  name?: string
  authorization_code?: string
}

/** Corps de POST /api/auth/apple, sans les champs vides : le jeton, le nonce brut (Apple n'en a reçu que le SHA-256),
 *  le nom s'il vient d'être donné, le code d'autorisation que le serveur échange contre un jeton révocable, puis le
 *  contexte d'inscription et le jeton Turnstile. */
export function appleLoginBody(idToken: string, rawNonce: string, name?: string | null,
  authorizationCode?: string | null, extras?: SsoExtras | null): AppleLoginBody {
  const n = (name ?? '').trim()
  const code = (authorizationCode ?? '').trim()
  return {
    id_token: idToken, nonce: rawNonce, ...(n ? { name: n } : {}), ...(code ? { authorization_code: code } : {}),
    ...ssoExtras(extras),
  }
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
