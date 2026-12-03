// FICHIER COPIÉ depuis shared/cm-core/api-assistant.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Assistant Chapote CM, mode « mes données » (docs/CM_MCP.md) : accord IA, permissions par compte, effacement des
// conversations. Types et appels communs au site (cm/src/api.ts) et à l'app (mobile/src/lib/api.ts) : chaque projet
// passe son transport (`assistantCalls({ call, callPage })`). 404 ou enabled:false : fonction éteinte.
// Le jeton court de l'assistant (ASSISTANT_TOKEN_PATH) est lu par chaque projet à sa façon : réponse 200, sinon null,
// sans jamais lever d'erreur (cookie same-origin sur le site, en-têtes de session dans l'app).
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'
import type { Platform } from './platforms.ts'
import type { CmRole } from './types.ts'

export type AiKind = 'stats' | 'planning' | 'captions'
/** L'assistant est-il proposé (sans session) ; fournisseur, version de la politique, durée de garde, âge minimum. */
export interface AiPublic { enabled: boolean; provider?: string | null; policy_version?: string; retention_days?: number; min_age?: number }
export interface AiConsent { enabled: boolean; stats: boolean; planning: boolean; captions: boolean; excluded_accounts: string[]; policy_version: string | null; provider: string | null }
export interface AiAccount {
  key: string; platform: Platform; alias: string; name: string | null; owner: boolean; role: CmRole; groups: string[]
  permissions: Record<AiKind, boolean> | null; excluded: boolean
}
export interface AiStatus {
  provider: string | null; policy_version: string; consent: AiConsent; active: boolean; needs_review: boolean
  old_enough: boolean; platforms: Platform[]; accounts: AiAccount[]
}
/** D'où vient l'accord (inscription, profil, conversation du site ; « mobile » : l'app). */
export type AiSource = 'inscription' | 'profil' | 'chat' | 'mobile'
/** Jeton court de l'assistant et pseudonymes des comptes (null côté projet : accord pas donné, mode public). */
export interface AssistantToken { token: string; aliases: Record<string, string> }
export const ASSISTANT_TOKEN_PATH = '/api/cm/assistant/token'

/** Appels de l'assistant, sur le transport du projet. */
export function assistantCalls(t: Transport) {
  const send = <T>(method: string, path: string, body?: unknown) => t.call<T>(path, jsonInit(method, body))
  return {
    getAiPublic: () => t.call<AiPublic>('/api/cm/assistant/public'),
    getAiStatus: () => t.call<AiStatus>('/api/cm/assistant/status'),
    putAiConsent: (change: Partial<Pick<AiConsent, 'enabled' | AiKind | 'excluded_accounts'>> & { source?: AiSource }) =>
      send<AiStatus>('PUT', '/api/cm/assistant/consent', change),
    putAiPermissions: (platform: Platform, id: number, perms: Record<AiKind, boolean>) =>
      send<AiStatus>('PUT', `/api/cm/assistant/accounts/${platform}/${id}/permissions`, perms),
    eraseAiConversations: () => send<{ deleted: number }>('POST', '/api/cm/assistant/conversations/erase'),
  }
}
