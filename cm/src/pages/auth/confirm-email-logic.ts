// Confirmation de l'adresse e-mail (/confirmer-email?token=…), sans React (testée dans confirm-email-logic.test.ts).

export const CONFIRM_EMAIL_PATH = '/confirmer-email'

/** Erreur d'appel à l'API sans réponse exploitable : réseau (statut 0 ou absent) ou serveur en panne (5xx). Réessayer
 *  la même demande a un sens ; un autre statut est un refus. */
export function isUnreachable(e: unknown): boolean {
  const status = (e as { status?: number } | null)?.status
  return status === undefined || status === 0 || status >= 500
}

/** Échec de POST /api/auth/verify-email/confirm : lien refusé (invalide, expiré, adresse changée) ou serveur
 *  injoignable, où réessayer le même lien a un sens. */
export type ConfirmFailure = 'invalid' | 'unavailable'

export const confirmFailure = (e: unknown): ConfirmFailure => isUnreachable(e) ? 'unavailable' : 'invalid'

/** Page proposée après une confirmation réussie : la connexion sans session, la liste d'attente sans accès à l'app,
 *  sinon le planning. */
export type ConfirmNext = 'login' | 'waitlist' | 'planning'

export function confirmNext(signedIn: boolean, access: string | null | undefined): ConfirmNext {
  if (!signedIn) return 'login'
  return access === 'waitlist' ? 'waitlist' : 'planning'
}

/** Jeton du lien du mail, '' s'il manque. */
export function confirmToken(search: string): string {
  return new URLSearchParams(search).get('token')?.trim() || ''
}

type Place = { pathname: string; search: string; hash: string }
type History = { state: unknown; replaceState: (state: unknown, unused: string, url: string) => void }

/** Retire les paramètres de l'adresse de la page de confirmation, sans nouvelle entrée d'historique, et rend le jeton
 *  qu'ils portaient ; null ailleurs ou sans paramètres. Le jeton confirme l'adresse de son destinataire : il ne doit
 *  rester ni dans l'historique, ni dans l'adresse lue par la mesure d'audience (PostHog, Clarity). */
export function stripConfirmToken(place: Place, history: History): string | null {
  if (place.pathname.replace(/\/+$/, '') !== CONFIRM_EMAIL_PATH || !place.search) return null
  const token = confirmToken(place.search)
  history.replaceState(history.state, '', place.pathname + place.hash)
  return token
}

let startToken = ''

/** Au démarrage, avant la mesure d'audience et le premier rendu : la page vue initiale part déjà sans le jeton. */
export function captureConfirmToken(): void {
  if (typeof window === 'undefined') return
  startToken = stripConfirmToken(window.location, window.history) ?? startToken
}

/** Jeton à confirmer : celui de l'ouverture du site, sinon celui de l'adresse (page atteinte sans rechargement). */
export function initialConfirmToken(): string {
  return startToken || (typeof window === 'undefined' ? '' : confirmToken(window.location.search))
}
