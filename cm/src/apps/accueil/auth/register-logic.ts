// Règles de l'inscription par e-mail et contexte joint à la création d'un compte, sans React (testées dans
// register-logic.test.ts).
import { signupContext, type SignupContext, type SignupGuard, type SignupOrigin } from '../../../core/socle/sso.ts'

/** Refus de l'anti-robot de POST /api/auth/register (400, `detail.code`). */
export type SignupRefusal = 'signup_rejected' | 'captcha_failed'

/** Envoi possible : config publique lue (`undefined` tant qu'elle ne l'est pas), puis jeton Turnstile reçu si elle
 *  publie une clé. Sans clé, le serveur n'exige pas de jeton. */
export function readyToSend(siteKey: string | null | undefined, token: string | null): boolean {
  if (siteKey === undefined) return false
  return !siteKey || !!token
}

/** Corps anti-robot ajouté à l'inscription : `elapsed_ms` compté depuis l'affichage du formulaire, et contexte. */
export function signupGuard(token: string | null, website: string, startedAt: number, now: number,
  context?: SignupContext): SignupGuard {
  return { turnstile_token: token, website, elapsed_ms: Math.max(0, now - startedAt), ...(context ? { context } : {}) }
}

/** Fuseau et langues lus dans le navigateur ; un navigateur qui ne les donne pas laisse le champ vide. */
export interface BrowserLocale { tz?: string | null; languages?: readonly string[] | null; language?: string | null }

/** Contexte d'inscription de la page : fuseau, langues préférées (à défaut la langue du navigateur), page d'origine. */
export function pageContext(origin: SignupOrigin, env: BrowserLocale): SignupContext {
  const langs = env.languages?.length ? env.languages : env.language ? [env.language] : []
  return signupContext(origin, { tz: env.tz, langs })
}

/** Fuseau IANA et langues de ce navigateur. */
export function browserLocale(): BrowserLocale {
  let tz: string | null = null
  try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || null } catch { /* Intl incomplet */ }
  const nav = typeof navigator === 'undefined' ? null : navigator
  return { tz, languages: nav?.languages ?? null, language: nav?.language ?? null }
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

/** Config publique à relire avant le prochain essai : le serveur exige un jeton Turnstile alors qu'aucune clé n'a été
 *  lue (config injoignable au chargement, ou clé ajoutée depuis). */
export const needsConfigReload = (siteKey: string | null | undefined, refusal: SignupRefusal | null) =>
  refusal === 'captcha_failed' && siteKey === null
