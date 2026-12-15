// FICHIER COPIÉ depuis shared/cm-core/socle/types-security.ts : ne le modifiez pas ici (node shared/sync.mjs).
export interface TwoFAChallenge { twofa_required: true; challenge: string; methods: { totp: boolean; passkey: boolean; recovery: boolean } }
export interface SessionRow {
  kind: 'web' | 'mobile'; id: number; label: string; app: string | null; platform: string | null; current: boolean
  created_at: string | null; last_seen_at: string | null; trusted: boolean; mfa: boolean
}
export interface TrustedRow { id: number; label: string; created_at: string | null; expires_at: string | null; last_used_at: string | null; current: boolean }

export interface TwoFAStatus { totp_enabled: boolean; passkeys: Passkey[]; recovery_remaining: number; required: boolean; enabled: boolean }

export interface Passkey { id: number; name: string | null; created_at: string | null; last_used_at: string | null }
