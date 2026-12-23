// Appels du socle lus par plusieurs features d'espace : avis, version de l'API, connexion Google et Apple, stockages
// Drive, compte (nom, mot de passe, suppression) et assistant.
import type { AccountDeleted } from '../../core/apps/espace/settings/account-deletion.ts'
import { APPLE_LOGIN_PATH, appleLoginBody, ssoExtras, type SsoExtras } from '../../core/socle/sso.ts'
import type { DriveSettings, Me, Storage } from '../../core/socle/types-accounts.ts'
import type { AiKind, AiStatus } from '../../core/socle/types-ai.ts'
import type { TwoFAChallenge } from '../../core/socle/types-security.ts'
import type { Platform, RetentionDays, RetentionPurged, StorageInfo, StorageState } from '../../core/socle/types.ts'
import { call, scopeQuery as q, send } from '../../lib/http'
import { webClient } from '../../lib/version'

/** « Donner mon avis » : texte libre, lu par l'administration. La version du site part avec (version.ts). */
export const sendFeedback = (text: string) =>
  send<{ ok: boolean }>('POST', '/api/cm/mobile/feedback', { context: 'general', text, client: webClient() })
/** Version de l'API (GET /api/version, ex. « v1.1.2 ») ; null si elle ne répond pas. */
export const getApiVersion = () => call<{ version: string }>('/api/version').then(r => r.version, () => null)
/** `extras` : contexte d'inscription et jeton Turnstile, lus seulement si le compte est créé (core/socle/sso.ts). */
export const googleLogin = (credential: string, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', '/api/auth/google', { credential, ...ssoExtras(extras) })
/** « Continuer avec Apple » : jeton d'Apple, nonce brut, nom donné à la première autorisation, code d'autorisation
 *  (révocation chez Apple à la suppression du compte), contexte d'inscription et jeton Turnstile : core/sso.ts. */
export const appleLogin = (idToken: string, rawNonce: string, name?: string | null, code?: string | null, extras?: SsoExtras) =>
  send<Me | TwoFAChallenge>('POST', APPLE_LOGIN_PATH, appleLoginBody(idToken, rawNonce, name, code, extras))
// Drive d'archivage des publications de l'outil (connexion Google « drive.file »)
export const startDriveOAuth = (org: number | null, name?: string) =>
  send<{ authorize_url: string }>('POST', '/api/cm/drive/oauth/start', { org_id: org, ...(name ? { name } : {}) })
/** Un stockage Google Drive : `state` et `used_bytes` sont ceux de ce Drive. */
export interface StorageItem extends DriveSettings {
  id: number; name: string; position: number; room_bytes: number | null; error: string | null
  used_bytes: number; state: StorageState
  assign: { accounts?: [Platform, number][]; groups?: number[] } | null
}
export type Storages = Storage & { storages: StorageItem[] }
export const getStorages = (org: number | null) => call<Storages>(`/api/cm/drive/storages${q(org)}`)
/** Durée de conservation des médias publiés de mon tiroir (null : jamais). */
export const putRetention = (retention_days: RetentionDays | null) => send<StorageInfo>('PUT', '/api/cm/storage/retention', { retention_days })
/** « Vider maintenant » : applique tout de suite la conservation choisie de mon tiroir. */
export const purgeRetention = () => send<RetentionPurged>('POST', '/api/cm/storage/retention/purge')
export const addStorage = (org: number | null, from_id: number, name: string) => send<Storages>('POST', `/api/cm/drive/storages${q(org)}`, { from_id, name })
export const patchStorage = (org: number | null, id: number, body: Record<string, unknown>) => send<Storages>('PATCH', `/api/cm/drive/storages/${id}${q(org)}`, body)
export const removeStorage = (org: number | null, id: number) => send<Storages>('DELETE', `/api/cm/drive/storages/${id}${q(org)}`)
export const saveName = (name: string) => send<Me>('PATCH', '/api/auth/me', { name })
export const changePassword = (current_password: string, new_password: string) => send<unknown>('POST', '/api/auth/password', { current_password, new_password })
export const forgotPasswordFor = (email: string) => send<unknown>('POST', '/api/auth/password/forgot', { email })
/** « Supprimer mon compte » : mot de passe d'un compte à mot de passe, rien pour Google ou Apple. Erreur : ApiError, à
 *  lire par `deletionErrorOutcome` de core/account-deletion.ts. */
export const deleteAccount = (password?: string) =>
  send<AccountDeleted>('DELETE', '/api/auth/me', password ? { password } : undefined)
export const getAiStatus = () => call<AiStatus>('/api/cm/assistant/status')
export const putAiPermissions = (platform: Platform, id: number, perms: Record<AiKind, boolean>) =>
  send<AiStatus>('PUT', `/api/cm/assistant/accounts/${platform}/${id}/permissions`, perms)
export const eraseAiConversations = () => send<{ deleted: number }>('POST', '/api/cm/assistant/conversations/erase')
