// Règles de l'inscription par e-mail et de la confirmation de l'adresse, sans React (testées dans register-logic.test.ts).
import type { SignupGuard } from '../../core/sso.ts'

/** Refus de l'anti-robot de POST /api/auth/register (400, `detail.code`). */
export type SignupRefusal = 'signup_rejected' | 'captcha_failed'

/** Envoi possible : config publique lue (`undefined` tant qu'elle ne l'est pas), puis jeton Turnstile reçu si elle
 *  publie une clé. Sans clé, le serveur n'exige pas de jeton. */
export function readyToSend(siteKey: string | null | undefined, token: string | null): boolean {
  if (siteKey === undefined) return false
  return !siteKey || !!token
}

/** Corps anti-robot ajouté à l'inscription : `elapsed_ms` compté depuis l'affichage du formulaire. */
export function signupGuard(token: string | null, website: string, startedAt: number, now: number): SignupGuard {
  return { turnstile_token: token, website, elapsed_ms: Math.max(0, now - startedAt) }
}

/** Code de refus de l'anti-robot, ou null pour toute autre erreur (adresse prise, réseau…). */
export function signupRefusal(e: unknown): SignupRefusal | null {
  const x = e as { status?: number; data?: { code?: unknown } } | null
  if (!x || x.status !== 400) return null
  const code = x.data?.code
  return code === 'signup_rejected' || code === 'captcha_failed' ? code : null
}

/** Un jeton Turnstile ne se vérifie qu'une fois : après un envoi raté qui en portait un, il faut un nouveau défi. */
export const needsWidgetReset = (siteKey: string | null | undefined, sentToken: string | null) => !!siteKey && !!sentToken

/** Échec de POST /api/auth/verify-email/confirm : lien refusé (invalide, expiré, adresse changée) ou serveur
 *  injoignable (réseau, 5xx), où réessayer le même lien a un sens. */
export type ConfirmFailure = 'invalid' | 'unavailable'

export function confirmFailure(e: unknown): ConfirmFailure {
  const status = (e as { status?: number } | null)?.status
  return status === undefined || status === 0 || status >= 500 ? 'unavailable' : 'invalid'
}

/** Page proposée après une confirmation réussie : la connexion sans session, la liste d'attente sans accès à l'app,
 *  sinon le planning. */
export type ConfirmNext = 'login' | 'waitlist' | 'planning'

export function confirmNext(signedIn: boolean, access: string | null | undefined): ConfirmNext {
  if (!signedIn) return 'login'
  return access === 'waitlist' ? 'waitlist' : 'planning'
}
