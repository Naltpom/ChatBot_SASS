// FICHIER COPIÉ depuis shared/cm-core/api-auth.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Connexion, profil et sécurité du compte (même compte que chapote.fr) : la personne connectée, nom, mot de passe,
// double authentification (application d'authentification, clés d'accès, codes de secours), appareils connectés et de
// confiance, identité du parcours d'inscription. Types des réponses, chemins et corps des connexions, appels faits
// avec la session, communs au site (cm/src/api.ts, api/securite.ts, api/parcours.ts) et à l'app (mobile/src/lib/api.ts,
// api-securite.ts, auth.ts) : chaque projet passe son transport (`authCalls({ call, callPage })`, `securityCalls(…)`).
// Restent dans chaque projet : les connexions elles-mêmes (le site avec son cookie, l'app sans session par callPublic
// puis son jeton d'appareil : seuls les chemins et les corps sont communs), WebAuthn (site), l'empreinte (app).
// Les chemins /api/auth/… gardent leur TEXTE exact : l'app choisit le domaine qui les sert d'après lui
// (mobile/src/lib/route-logic.ts → baseFor). Contrats : api/src/routers/auth.py, twofa.py, cm_mobile.py (identité).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'

/** La personne connectée (GET /api/auth/me). `auth_source` : 'local' (mot de passe), 'google', 'apple' (sso.ts →
 *  ssoSource) ou un autre fournisseur à venir. */
export interface Me {
  id: number; email: string; name: string; avatar_url?: string | null
  auth_source?: 'local' | 'google' | 'apple' | string
  /** Admin de cm (l'app de la requête), pas de chapote.fr. */
  is_superadmin?: boolean
  twofa_enabled?: boolean; email_verified?: boolean
  /** Champs récents, facultatifs (API plus ancienne) : `app` (« cm »), propriétaire de la plateforme, adhésions. */
  app?: string; is_platform_owner?: boolean; memberships?: Membership[]
  nickname?: string | null; first_name?: string | null; last_name?: string | null; birth_date?: string | null
}
/** Adhésion à une app Chapote (un compte Chapote, une adhésion par app : cm, chapote, music…). */
export interface Membership { app: string; status: 'active' | 'waitlist' | 'blocked'; role: 'member' | 'admin' | 'service' }
/** Réponse d'une connexion qui demande le second facteur (code, clé d'accès ou code de secours). */
export interface TwoFAChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }

/** Réponse de connexion qui demande le code de double authentification (une réponse « connecté » contient
 *  aussi `twofa_required: false` : ne pas se fier à la seule présence du champ). */
export function isChallenge(r: unknown): r is TwoFAChallenge {
  const x = r as { twofa_required?: unknown; challenge?: unknown } | null
  return !!x && x.twofa_required === true && typeof x.challenge === 'string'
}

// ---- Connexion : chemins et corps (le transport, avec ou sans session, reste à chaque projet)
export const LOGIN_PATH = '/api/auth/login'
export const REGISTER_PATH = '/api/auth/register'
export const GOOGLE_LOGIN_PATH = '/api/auth/google'
export const FORGOT_PASSWORD_PATH = '/api/auth/password/forgot'
export const LOGOUT_PATH = '/api/auth/logout'
/** Se déconnecter de partout : ce site ou cette app et les autres apps Chapote (chapote.fr, music, emails). */
export const LOGOUT_ALL_PATH = '/api/auth/logout-all'
/** DELETE : suppression du compte (même chemin que le profil, GET /api/auth/me). */
export const DELETE_ACCOUNT_PATH = '/api/auth/me'
export const loginBody = (email: string, password: string) => ({ email, password })
/** Inscription d'un compte perso, sans invitation d'équipe (champs attendus par chapote.fr). */
export const registerBody = (name: string, email: string, password: string) =>
  ({ name, email, password, account_type: 'perso' as const, invites: [] as string[] })
/** Second facteur : code de l'application d'authentification, ou code de secours. */
export const codeLoginPath = (recovery: boolean) => (recovery ? '/api/auth/2fa/login/recovery' : '/api/auth/2fa/login/totp')
/** `remember_device` : « C'est mon appareil » (site : 14 jours sur ce navigateur) ; absent, rien n'est envoyé (l'app
 *  garde son jeton d'appareil). */
export const codeLoginBody = (challenge: string, code: string, remember_device?: boolean) =>
  (remember_device === undefined ? { challenge, code } : { challenge, code, remember_device })

// ---- Sécurité
export interface Passkey { id: number; name: string | null; created_at: string | null; last_used_at: string | null }
export interface TwoFAStatus { totp_enabled: boolean; passkeys: Passkey[]; recovery_remaining: number; required: boolean; enabled: boolean }
/** Appareil connecté : navigateur (`web`) ou téléphone (`mobile`) ; `current` : celui qui lit la liste. */
export interface SessionRow {
  kind: 'web' | 'mobile'; id: number; label: string; app: string | null; platform: string | null; current: boolean
  created_at: string | null; last_seen_at: string | null; trusted: boolean; mfa: boolean
}
export interface TrustedRow { id: number; label: string; created_at: string | null; expires_at: string | null; last_used_at: string | null; current: boolean }

// ---- Parcours du nouvel utilisateur : identité, conditions, âge minimum (api/src/routers/cm_mobile.py)
export interface Identity {
  done: boolean; first_name: string | null; last_name: string | null; birth_date: string | null
  /** Version des conditions acceptée, version en vigueur, et l'accord est-il à jour. */
  terms_version: string | null; terms_current: string; terms_ok: boolean
  min_age: number; blocked_until: string | null
  legal: { cgu: string; cgv: string; privacy: string }
}
export interface IdentityIn { first_name: string; last_name: string; birth_date: string; accept_terms: boolean }

// Deux fabriques, découpées selon leur point d'usage : un objet construit garde toutes ses fonctions (Rollup ne sait
// pas en retirer une propriété). Le module principal du site n'instancie que `authCalls` ; `securityCalls` ne l'est
// que par la page Sécurité (cm/src/api/securite.ts, chargée à la demande) et par l'écran Sécurité de l'app.

/** Le compte : la personne connectée, nom, mot de passe, suppression, état de la double authentification, identité. */
export function authCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getMe: () => t.call<Me>('/api/auth/me'),
    saveName: (name: string) => send<Me>('PATCH', '/api/auth/me', { name }),
    changePassword: (current_password: string, new_password: string) =>
      send<unknown>('POST', '/api/auth/password', { current_password, new_password }),
    /** Lien pour choisir un (nouveau) mot de passe, envoyé par e-mail (comptes à mot de passe seulement). */
    forgotPassword: (email: string) => send<unknown>('POST', FORGOT_PASSWORD_PATH, { email }),
    /** « Supprimer mon compte » : compte fermé tout de suite, données effacées sous 7 jours (account-deletion.ts).
     *  `password` : compte à mot de passe ; un compte Google ou Apple n'envoie rien (connexion récente exigée). */
    deleteAccount: (password?: string) =>
      send<{ deleted: boolean; purge_within_days: number }>('DELETE', DELETE_ACCOUNT_PATH, password ? { password } : {}),
    get2fa: () => t.call<TwoFAStatus>('/api/auth/2fa/status'),

    getIdentity: () => t.call<Identity>('/api/cm/mobile/identity'),
    putIdentity: (body: IdentityIn) => send<Identity>('PUT', '/api/cm/mobile/identity', body),
  }
}

/** Sécurité et connexion : appareils connectés et de confiance, application d'authentification, codes de secours,
 *  clés d'accès du compte. */
export function securityCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getSessions: () => t.call<{ sessions: SessionRow[]; trusted_devices: TrustedRow[] }>('/api/auth/sessions'),
    /** `current` : c'était cet appareil (déconnecté). */
    revokeSession: (s: Pick<SessionRow, 'kind' | 'id'>) => send<{ ok: boolean; current: boolean }>('DELETE', `/api/auth/sessions/${s.kind}/${s.id}`),
    revokeOtherSessions: () => send<{ ok: boolean; signed_out: number }>('POST', '/api/auth/sessions/revoke-others'),
    revokeTrusted: (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/trusted-devices/${id}`),
    totpSetup: () => send<{ secret: string; otpauth_uri: string }>('POST', '/api/auth/2fa/totp/setup'),
    totpEnable: (code: string) => send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/totp/enable', { code }),
    totpDisable: (code: string) => send<{ ok: boolean }>('POST', '/api/auth/2fa/totp/disable', { code }),
    regenerateCodes: (code: string) => send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/recovery/regenerate', { code }),
    /** Retire une clé d'accès du compte (liste dans get2fa). */
    removePasskey: (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/2fa/webauthn/credentials/${id}`),
  }
}
