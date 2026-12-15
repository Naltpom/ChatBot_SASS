// Appels des pages hors connexion : liste d'attente, avis sans compte, connexion, inscription, confirmation d'adresse.
import type { SignupGuard } from '../../core/socle/sso.ts'
import type { Me } from '../../core/socle/types-accounts.ts'
import type { BetaForm, BetaTiming, LaunchMe } from '../../core/socle/types-launch.ts'
import type { TwoFAChallenge } from '../../core/socle/types-security.ts'
import { appHeaders, send } from '../../lib/http'
import { getLang } from '../../lib/i18n'
import { webClient } from '../../lib/version'

/** Envoi du questionnaire : `final` faux = brouillon d'une étape ; vrai = demande finalisée (e-mail du ticket). */
export type BetaSave = Partial<BetaForm> & { name?: string; step?: number; final?: boolean; timing?: BetaTiming }
export const saveBetaForm = (f: BetaSave) => send<LaunchMe>('PUT', '/api/cm/launch/me', { ...f, lang: getLang() })
/** Le chrono seul. `keepalive` : part même si l'onglet se ferme (envoyé quand la page se cache). */
export const sendTiming = (tm: BetaTiming, keepalive = false) =>
  fetch('/api/cm/launch/me/timing', {
    method: 'POST', keepalive, credentials: 'same-origin', body: JSON.stringify(tm),
    headers: { 'Content-Type': 'application/json', ...appHeaders() },
  }).then(() => undefined, () => undefined)
export const leaveWaitlist = () => send<LaunchMe>('DELETE', '/api/cm/launch/me')
/** « Donner mon avis » sans compte : formulaire public (anti-robot Turnstile). */
export const getContactConfig = () => send<{ enabled: boolean; turnstile_site_key: string | null }>('GET', '/api/cm/mobile/contact-config')
export const sendContact = (body: { name: string; email: string; message: string; website: string; elapsed_ms: number; turnstile_token: string | null }) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/contact', { ...body, client: webClient() })
export const login = (email: string, password: string) => send<Me | TwoFAChallenge>('POST', '/api/auth/login', { email, password })
/** `guard` : anti-robot exigé par l'API pour une inscription faite sur le site, et contexte d'inscription (core/socle/sso.ts). */
export const register = (name: string, email: string, password: string, guard?: SignupGuard) =>
  send<Me>('POST', '/api/auth/register', { name, email, password, account_type: 'perso', invites: [], ...guard })
export const forgotPassword = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
/** Lien du mail de confirmation (page /confirmer-email) : 401 si le jeton est invalide, expiré ou d'une autre adresse. */
export const confirmEmail = (token: string) => send<{ verified: boolean }>('POST', '/api/auth/verify-email/confirm', { token })
