// FICHIER COPIÉ depuis shared/cm-core/apps/espace/accounts/meta-testers.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Connexion Instagram et Threads pendant la phase de test des apps Meta, règles communes au site (cm/) et à l'app
// (mobile/) : seuls les comptes invités comme testeurs, invitation acceptée, peuvent se connecter. L'écran d'erreur
// de la connexion montre alors la page où accepter l'invitation et, si Chapote ne connaît pas encore le pseudo, un
// champ pour l'envoyer aux admins (POST /api/cm/{plateforme}/oauth/failure, api/src/services/cm_meta_testers.py).

export type TesterPlatform = 'instagram' | 'threads'

/** Code du détail d'erreur de POST /api/cm/{instagram|threads}/oauth/exchange quand Meta refuse un compte pas testeur. */
export const META_TESTER_CODE = 'meta_tester'

/** Threads : « The user has not accepted the invite to test the app », parfois rendu au retour de l'autorisation. */
export const THREADS_NOT_TESTER_CODE = '1349245'

/** Page où accepter l'invitation : Instagram, onglet « Invitations de testeur » ; Threads, « Autorisations du site
 *  web → Invitations » des paramètres du compte. Liens universels : l'app Instagram ou Threads les ouvre si elle est
 *  installée. */
export const TESTER_INVITE_URL: Record<TesterPlatform, string> = {
  instagram: 'https://www.instagram.com/accounts/manage_access/',
  threads: 'https://www.threads.com/settings/account',
}

/** Échec signalé aux admins : corps `{error?, username?}`, réponse `{ok, sent}` (`sent` faux : déjà signalé dans les
 *  24 h). */
export const testerFailurePath = (platform: TesterPlatform) => `/api/cm/${platform}/oauth/failure`
export interface TesterFailureBody { error?: string; username?: string }
export interface TesterFailureResult { ok: boolean; sent: boolean }

export const TESTER_USERNAME_MAX = 30
export const TESTER_ERROR_MAX = 300
const USERNAME_RE = /^[A-Za-z0-9._]{1,30}$/

export const isTesterPlatform = (platform: string): platform is TesterPlatform =>
  platform === 'instagram' || platform === 'threads'

/** Échec de la connexion tel que l'écran le voit : paramètres du retour de l'autorisation, ou détail de l'erreur de
 *  l'échange du code. */
export interface ConnectFailure {
  callbackError?: string | null
  callbackErrorCode?: string | null
  apiCode?: string | null
  usernameKnown?: boolean | null
}

const denied = (f: ConnectFailure) => f.callbackError === 'access_denied'

/** Aide « compte testeur » (étapes et lien d'invitation) sur l'écran d'erreur : refus de Meta reconnu par l'API, ou
 *  erreur rendue par Meta au retour de l'autorisation, sauf un refus de la personne elle-même. */
export function showTesterHelp(platform: string, f: ConnectFailure): boolean {
  if (!isTesterPlatform(platform)) return false
  if (f.apiCode === META_TESTER_CODE || f.callbackErrorCode === THREADS_NOT_TESTER_CODE) return true
  return !!f.callbackError && !denied(f)
}

/** Plateforme de l'aide testeur à montrer, ou null. L'aide remplace alors le texte de l'erreur, qui en répète les
 *  étapes. */
export const testerHelpFor = (platform: string, f: ConnectFailure): TesterPlatform | null =>
  isTesterPlatform(platform) && showTesterHelp(platform, f) ? platform : null

/** Champ « Votre pseudo » : seulement avec l'aide testeur, et quand l'API ne connaît pas déjà le pseudo. */
export const askTesterUsername = (platform: string, f: ConnectFailure): boolean =>
  showTesterHelp(platform, f) && !f.usernameKnown

/** Erreur du retour de l'autorisation à signaler aux admins (l'API ne l'a pas vue), ou null. */
export function callbackReport(platform: string, f: ConnectFailure): string | null {
  if (!isTesterPlatform(platform) || !f.callbackError || denied(f)) return null
  const code = f.callbackErrorCode ? ` (${f.callbackErrorCode})` : ''
  return `${f.callbackError}${code}`.slice(0, TESTER_ERROR_MAX)
}

/** Pseudo saisi sans « @ » ni espaces, ou null s'il n'a pas la forme d'un pseudo Instagram ou Threads. */
export function cleanTesterUsername(raw: string): string | null {
  const name = raw.trim().replace(/^@+/, '').trim()
  return USERNAME_RE.test(name) ? name : null
}
