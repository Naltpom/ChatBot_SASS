// Anti-robot Turnstile de l'onglet « Créer » : page servie par l'API (GET /api/cm/mobile/turnstile) dans une WebView
// invisible, qui remet ses états à l'app en JSON par postMessage. L'inscription n'attend jamais le jeton : sans lui,
// elle part quand même et le serveur note son absence.

export const TURNSTILE_PATH = '/api/cm/mobile/turnstile'
const CLOUDFLARE = 'https://challenges.cloudflare.com/'
const TOKEN_MAX = 4000

export type TurnstileMessage =
  | { type: 'token'; token: string }
  | { type: 'error'; code: string }
  | { type: 'expired' }
  | { type: 'interactive' }
  | { type: 'no-key' }

export type TurnstileEvent =
  | TurnstileMessage
  /** La page ne s'est pas chargée (hors ligne, erreur HTTP). */
  | { type: 'load-failed' }
  /** « Réessayer » après une erreur. */
  | { type: 'retry' }
  /** Le jeton est parti avec une inscription : il ne sert qu'une fois, un nouveau est demandé. */
  | { type: 'used' }
  /** Le formulaire « Créer » est quitté : la WebView est démontée, un jeton gardé serait périmé au retour. */
  | { type: 'reset' }

/** `waiting` : jeton en préparation ; `ready` : jeton prêt ; `error` : à réessayer ; `off` : pas de vérification
 *  (serveur sans clé, ou build sans WebView). `visible` : Turnstile demande un geste, la WebView s'affiche.
 *  `attempt` : clé de la WebView, qui se recharge quand elle change. */
export interface TurnstileState {
  status: 'waiting' | 'ready' | 'error' | 'off'
  token: string | null
  visible: boolean
  attempt: number
}

export function turnstileInitial(available: boolean): TurnstileState {
  return { status: available ? 'waiting' : 'off', token: null, visible: false, attempt: 0 }
}

export function turnstileUrl(apiUrl: string, lang: string): string {
  return `${apiUrl.replace(/\/+$/, '')}${TURNSTILE_PATH}?lang=${lang === 'en' ? 'en' : 'fr'}`
}

/** Message de la page, ou null s'il est illisible ou d'un autre type. */
export function parseTurnstileMessage(data: string): TurnstileMessage | null {
  let m: unknown
  try { m = JSON.parse(data) } catch { return null }
  if (!m || typeof m !== 'object') return null
  const { type, token, code } = m as { type?: unknown; token?: unknown; code?: unknown }
  if (type === 'token') {
    return typeof token === 'string' && token && token.length <= TOKEN_MAX ? { type, token } : null
  }
  if (type === 'error') return { type, code: typeof code === 'string' ? code.slice(0, 40) : '' }
  if (type === 'expired' || type === 'interactive' || type === 'no-key') return { type }
  return null
}

export function turnstileReducer(state: TurnstileState, event: TurnstileEvent): TurnstileState {
  if (state.status === 'off') return state
  switch (event.type) {
    case 'token': return { ...state, status: 'ready', token: event.token, visible: false }
    case 'error':
    case 'load-failed': return { ...state, status: 'error', token: null, visible: false }
    // Turnstile renouvelle seul un jeton expiré.
    case 'expired': return { ...state, status: 'waiting', token: null }
    case 'interactive': return { ...state, status: 'waiting', visible: true }
    case 'no-key': return { ...state, status: 'off', token: null, visible: false }
    case 'retry':
    case 'used': return { ...state, status: 'waiting', token: null, visible: false, attempt: state.attempt + 1 }
    case 'reset':
      return state.status === 'waiting' && !state.token && !state.visible
        ? state : { ...state, status: 'waiting', token: null, visible: false }
  }
}

/** Navigation demandée par la WebView : la page elle-même et les cadres de Turnstile se chargent ; un lien suivi
 *  (confidentialité de Cloudflare) s'ouvre dans le navigateur ; le reste est bloqué. */
export function turnstileNavigation(url: string, pageUrl: string, isTopFrame: boolean): 'load' | 'external' | 'block' {
  if (url === pageUrl) return 'load'
  if (!isTopFrame) return url.startsWith(CLOUDFLARE) || url.startsWith('about:') ? 'load' : 'block'
  return url.startsWith('https://') ? 'external' : 'block'
}
