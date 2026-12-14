// FICHIER COPIÉ depuis shared/cm-core/socle/types-ai.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { CmRole } from './types-accounts.ts'
import type { Platform } from './types.ts'

export type AiKind = 'stats' | 'planning' | 'captions'
export interface AiConsent { enabled: boolean; stats: boolean; planning: boolean; captions: boolean; excluded_accounts: string[]; policy_version: string | null; provider: string | null }
export interface AiAccount {
  key: string; platform: Platform; alias: string; name: string | null; owner: boolean; role: CmRole; groups: string[]
  permissions: Record<AiKind, boolean> | null; excluded: boolean
}
export interface AiStatus {
  provider: string | null; policy_version: string; consent: AiConsent; active: boolean; needs_review: boolean
  old_enough: boolean; platforms: Platform[]; accounts: AiAccount[]
}
