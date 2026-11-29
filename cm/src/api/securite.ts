// Appels de l'API pour la sécurité et la connexion : appareils connectés et de confiance, vérification en deux
// étapes (application d'authentification, clés d'accès, codes de secours), re-vérification (step-up), connexion
// par clé d'accès sans mot de passe. Contrats : api/src/routers/auth.py et twofa.py.
import { call, type Me, type TwoFAChallenge } from '../api'
export { get2fa, type Passkey, type TwoFAStatus } from '../api'
import { createPasskey, signWithPasskey } from '../webauthn'

const send = <T>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

// ---- Appareils
export interface SessionRow {
  kind: 'web' | 'mobile'; id: number; label: string; app: string | null; platform: string | null; current: boolean
  created_at: string | null; last_seen_at: string | null; trusted: boolean; mfa: boolean
}
export interface TrustedRow { id: number; label: string; created_at: string | null; expires_at: string | null; last_used_at: string | null; current: boolean }
export const getSessions = () => call<{ sessions: SessionRow[]; trusted_devices: TrustedRow[] }>('/api/auth/sessions')
/** `current` : c'était ce navigateur (le cookie est effacé : déconnecté). */
export const revokeSession = (s: Pick<SessionRow, 'kind' | 'id'>) => send<{ ok: boolean; current: boolean }>('DELETE', `/api/auth/sessions/${s.kind}/${s.id}`)
export const revokeOtherSessions = () => send<{ ok: boolean; signed_out: number }>('POST', '/api/auth/sessions/revoke-others')
export const revokeTrusted = (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/trusted-devices/${id}`)

// ---- Vérification en deux étapes
export const totpSetup = () => send<{ secret: string; otpauth_uri: string }>('POST', '/api/auth/2fa/totp/setup')
export const totpEnable = (code: string) => send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/totp/enable', { code })
export const totpDisable = (code: string) => send<{ ok: boolean }>('POST', '/api/auth/2fa/totp/disable', { code })
export const regenerateCodes = (code: string) => send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/recovery/regenerate', { code })
/** Nouveaux codes de secours avec une clé d'accès (compte sans application d'authentification) ; null : annulé. */
export async function regenerateCodesWithPasskey(): Promise<string[] | null> {
  const { options } = await send<{ options: string }>('POST', '/api/auth/2fa/recovery/regenerate/passkey/begin')
  const credential = await signWithPasskey(options)
  if (!credential) return null
  return (await send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/recovery/regenerate/passkey/complete', { credential })).recovery_codes
}
export const removePasskey = (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/2fa/webauthn/credentials/${id}`)
/** Ajoute une clé d'accès à ce compte. null : annulé. `recovery_codes` : la première méthode du compte en crée. */
export async function addPasskey(name: string): Promise<{ name: string; recovery_codes: string[] | null } | null> {
  const { options } = await send<{ options: string }>('POST', '/api/auth/2fa/webauthn/register/begin')
  const credential = await createPasskey(options)
  if (!credential) return null
  return send<{ ok: boolean; name: string; recovery_codes: string[] | null }>('POST', '/api/auth/2fa/webauthn/register/complete', { name, credential })
}

// ---- Connexion : second facteur (`remember_device` : « C'est mon appareil », 14 jours sur ce navigateur)
export const codeLogin = (challenge: string, code: string, recovery: boolean, remember_device: boolean) =>
  send<Me>('POST', recovery ? '/api/auth/2fa/login/recovery' : '/api/auth/2fa/login/totp', { challenge, code, remember_device })
/** Second facteur par clé d'accès ; null : annulé. */
export async function passkeyLogin(challenge: string, remember_device: boolean): Promise<Me | null> {
  const { options } = await send<{ options: string }>('POST', '/api/auth/2fa/login/webauthn/begin', { challenge })
  const credential = await signWithPasskey(options)
  if (!credential) return null
  return send<Me>('POST', '/api/auth/2fa/login/webauthn/complete', { challenge, credential, remember_device })
}
/** Connexion sans mot de passe avec une clé d'accès (le navigateur propose les clés de chapote.fr) ; null : annulé. */
export async function passwordlessLogin(): Promise<Me | null> {
  const { options, ceremony } = await send<{ options: string; ceremony: string }>('POST', '/api/auth/2fa/passkey/begin')
  const credential = await signWithPasskey(options)
  if (!credential) return null
  return send<Me>('POST', '/api/auth/2fa/passkey/complete', { ceremony, credential })
}
/** Re-vérification de la session ouverte : même défi que la connexion, validé par codeLogin / passkeyLogin. */
export const stepUp = () => send<TwoFAChallenge>('POST', '/api/auth/2fa/step-up')
