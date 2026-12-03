// Appels de l'API pour la sécurité et la connexion : appareils connectés et de confiance, vérification en deux
// étapes (application d'authentification, clés d'accès, codes de secours), re-vérification (step-up), connexion
// par clé d'accès sans mot de passe. Contrats : api/src/routers/auth.py et twofa.py. Appareils, application
// d'authentification, codes de secours, retrait d'une clé et second facteur par code : communs avec l'app
// (core/api-auth.ts) ; WebAuthn (créer ou utiliser une clé d'accès dans le navigateur) reste au site.
import { call, callPage, send, type Me, type TwoFAChallenge } from '../api'
export { get2fa, type Passkey, type TwoFAStatus } from '../api'
import { codeLoginBody, codeLoginPath, securityCalls } from '../core/api-auth.ts'
import { createPasskey, signWithPasskey } from '../webauthn'

export type { SessionRow, TrustedRow } from '../core/api-auth.ts'
export const {
  getSessions, revokeSession, revokeOtherSessions, revokeTrusted, totpSetup, totpEnable, totpDisable, regenerateCodes, removePasskey,
} = securityCalls({ call, callPage })

/** Nouveaux codes de secours avec une clé d'accès (compte sans application d'authentification) ; null : annulé. */
export async function regenerateCodesWithPasskey(): Promise<string[] | null> {
  const { options } = await send<{ options: string }>('POST', '/api/auth/2fa/recovery/regenerate/passkey/begin')
  const credential = await signWithPasskey(options)
  if (!credential) return null
  return (await send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/recovery/regenerate/passkey/complete', { credential })).recovery_codes
}
/** Ajoute une clé d'accès à ce compte. null : annulé. `recovery_codes` : la première méthode du compte en crée. */
export async function addPasskey(name: string): Promise<{ name: string; recovery_codes: string[] | null } | null> {
  const { options } = await send<{ options: string }>('POST', '/api/auth/2fa/webauthn/register/begin')
  const credential = await createPasskey(options)
  if (!credential) return null
  return send<{ ok: boolean; name: string; recovery_codes: string[] | null }>('POST', '/api/auth/2fa/webauthn/register/complete', { name, credential })
}

// ---- Connexion : second facteur (`remember_device` : « C'est mon appareil », 14 jours sur ce navigateur)
export const codeLogin = (challenge: string, code: string, recovery: boolean, remember_device: boolean) =>
  send<Me>('POST', codeLoginPath(recovery), codeLoginBody(challenge, code, remember_device))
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
