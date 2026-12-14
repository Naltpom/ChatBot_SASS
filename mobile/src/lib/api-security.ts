// Sécurité et connexion (Réglages → Sécurité) : appareils connectés et de confiance, vérification en deux étapes.
// Mêmes routes que le site (api/src/routers/auth.py, twofa.py), servies par chapote.fr (lib/route-logic.ts).
import { call } from './http'
import type { SessionRow, TrustedRow } from '../core/types-security.ts'
export type { SessionRow, TrustedRow }

const send = <T,>(method: string, path: string, body?: unknown) =>
  call<T>(path, { method, body: body === undefined ? undefined : JSON.stringify(body) })

export const getSessions = () => call<{ sessions: SessionRow[]; trusted_devices: TrustedRow[] }>('/api/auth/sessions')
/** `current` : c'était ce téléphone (son jeton ne vaut plus : déconnecté). */
export const revokeSession = (s: Pick<SessionRow, 'kind' | 'id'>) => send<{ ok: boolean; current: boolean }>('DELETE', `/api/auth/sessions/${s.kind}/${s.id}`)
export const revokeOtherSessions = () => send<{ ok: boolean; signed_out: number }>('POST', '/api/auth/sessions/revoke-others')
export const revokeTrusted = (id: number) => send<{ ok: boolean }>('DELETE', `/api/auth/trusted-devices/${id}`)

export interface TwoFAStatus {
  totp_enabled: boolean; passkeys: { id: number; name: string | null; created_at: string | null; last_used_at: string | null }[]
  recovery_remaining: number; required: boolean; enabled: boolean
}
export const get2fa = () => call<TwoFAStatus>('/api/auth/2fa/status')
export const regenerateCodes = (code: string) => send<{ recovery_codes: string[] }>('POST', '/api/auth/2fa/recovery/regenerate', { code })
