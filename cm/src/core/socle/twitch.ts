// FICHIER COPIÉ depuis shared/cm-core/socle/twitch.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Chaînes Twitch connectées à Clip Maker, communes au site et à l'app (contrat : docs/CM.md, « Twitch »). Elles se
// connectent et se gèrent dans Mes réseaux, comme toute connexion. Sans interface ; libellés en français, traduits par
// le t() de chaque projet.

export type TwitchStatus = 'ok' | 'reconnect'

/** Chaîne connectée telle que l'API la renvoie : jamais de jeton. */
export interface TwitchAccount {
  id: number
  twitch_user_id: string
  login: string
  display_name: string
  profile_image_url: string | null
  /** « partner », « affiliate » ou vide. */
  broadcaster_type: string
  scopes: string[]
  status: TwitchStatus
  connected_at: string | null
  checked_at: string | null
}

/** GET /api/cm/twitch/accounts ; `enabled` faux : Twitch n'est pas configuré sur le serveur. */
export interface TwitchAccounts { enabled: boolean; accounts: TwitchAccount[] }

/** POST /api/cm/twitch/oauth/exchange ; `created` faux : chaîne déjà connectée, reconnectée. */
export interface TwitchExchange { account: TwitchAccount; created: boolean }

export interface TwitchStatusView { label: string; tone: 'ok' | 'warn' }

/** État affiché d'une chaîne ; un état inconnu se lit « à reconnecter », pour ne jamais annoncer une connexion qui
 *  ne marche pas. */
export function twitchStatusView(a: Pick<TwitchAccount, 'status'>): TwitchStatusView {
  return a.status === 'ok'
    ? { label: 'Connectée', tone: 'ok' }
    : { label: 'À reconnecter', tone: 'warn' }
}

/** Nom affiché d'une chaîne : son nom Twitch, sinon son identifiant de connexion. */
export const twitchName = (a: Pick<TwitchAccount, 'display_name' | 'login'>): string => a.display_name || a.login

export const TWITCH_ERROR_LABEL = {
  twitch_disabled: 'La connexion Twitch n’est pas encore disponible.',
  twitch_too_many: 'Trop de tentatives de connexion Twitch : réessayez dans une heure.',
  twitch_bad_state: 'Lien de connexion Twitch invalide ou expiré : relancez « Connecter Twitch ».',
  twitch_code_invalid: 'Twitch a refusé l’autorisation : relancez « Connecter Twitch ».',
  twitch_scope_missing: 'Twitch n’a pas donné l’accès aux clips de la chaîne : reconnectez-la en acceptant toutes les autorisations.',
  twitch_not_found: 'Chaîne Twitch introuvable.',
  twitch_reconnect: 'L’autorisation Twitch a expiré ou a été retirée : reconnectez la chaîne.',
  twitch_rate_limited: 'Trop de requêtes vers Twitch. Réessayez dans quelques minutes.',
  twitch_unavailable: 'Twitch ne répond pas pour le moment. Réessayez dans quelques minutes.',
} as const
export type TwitchErrorCode = keyof typeof TWITCH_ERROR_LABEL
const CODES: ReadonlySet<string> = new Set(Object.keys(TWITCH_ERROR_LABEL))

/** Code Twitch d'une erreur d'appel (`data.code` de l'ApiError du site ou de l'app), sinon null. */
export function twitchErrorCode(e: unknown): TwitchErrorCode | null {
  const data = e && typeof e === 'object' ? (e as { data?: unknown }).data : null
  const code = data && typeof data === 'object' ? (data as { code?: unknown }).code : null
  return typeof code === 'string' && CODES.has(code) ? code as TwitchErrorCode : null
}

/** Libellé (en français) d'une erreur Twitch connue, sinon null : l'écran affiche alors le message de l'erreur. */
export function twitchErrorLabel(e: unknown): string | null {
  const code = twitchErrorCode(e)
  return code ? TWITCH_ERROR_LABEL[code] : null
}

/** Page Mes réseaux du site, où revient la personne une fois la chaîne connectée. */
export const TWITCH_RETURN_PATH = '/comptes'
export const TWITCH_CONNECTED = 'Chaîne Twitch connectée'
export const TWITCH_CANCELLED = 'Connexion annulée'

/** Rubrique Twitch de Mes réseaux : `hidden` sans Clip Maker (tout 403, dont `clip_off`) ou quand Twitch n'est pas
 *  configuré sur le serveur (`enabled` faux), pour ne pas proposer une connexion qui ne servirait à rien. */
export type TwitchRubric = 'loading' | 'hidden' | 'error' | 'ready'

export function twitchRubric(data: Pick<TwitchAccounts, 'enabled'> | null, error: unknown): TwitchRubric {
  if (error) return (error as { status?: unknown }).status === 403 ? 'hidden' : 'error'
  if (!data) return 'loading'
  return data.enabled ? 'ready' : 'hidden'
}

/** Une chaîne à reconnecter propose « Reconnecter » : Twitch redemande l'autorisation (`force_verify`). */
export const twitchNeedsReconnect = (a: Pick<TwitchAccount, 'status'>): boolean => twitchStatusView(a).tone === 'warn'

export type TwitchCallback =
  | { kind: 'exchange'; code: string; state: string }
  | { kind: 'cancelled' }
  | { kind: 'error'; text: string; vars: Record<string, string> }

/** Valeur décodée d'un paramètre ; un `%` mal formé vaut null (paramètre ignoré). */
function decode(s: string): string | null {
  try {
    return decodeURIComponent(s.replaceAll('+', ' '))
  } catch {
    return null
  }
}

function params(search: string): Record<string, string> {
  const out: Record<string, string> = {}
  for (const part of search.replace(/^\?/, '').split('&')) {
    const i = part.indexOf('=')
    const k = decode(i < 0 ? part : part.slice(0, i))
    const v = i < 0 ? '' : decode(part.slice(i + 1))
    if (k && v !== null && !(k in out)) out[k] = v
  }
  return out
}

/** Longueur affichée au plus du code d'erreur de l'adresse de retour. */
const ERROR_MAX = 120

/** Paramètres de /twitch/callback : refus de la personne (`access_denied`), autre erreur de Twitch, réponse
 *  incomplète, ou code et state à échanger. Seul le code d'erreur s'affiche, coupé : `error_description` est un
 *  texte libre de l'adresse, que n'importe qui peut fabriquer. */
export function readTwitchCallback(search: string): TwitchCallback {
  const p = params(search)
  if (p.error === 'access_denied') return { kind: 'cancelled' }
  if (p.error) return { kind: 'error', text: 'Connexion Twitch interrompue ({reason}).', vars: { reason: p.error.slice(0, ERROR_MAX) } }
  if (!p.code || !p.state) return { kind: 'error', text: 'Connexion Twitch interrompue : réponse incomplète.', vars: {} }
  return { kind: 'exchange', code: p.code, state: p.state }
}

/** Adresse d'autorisation renvoyée par l'API : seule une page d'autorisation de Twitch s'ouvre. */
export const isTwitchAuthorizeUrl = (url: string): boolean => /^https:\/\/id\.twitch\.tv\/oauth2\/authorize\?/.test(url)
