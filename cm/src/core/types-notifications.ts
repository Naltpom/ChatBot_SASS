// FICHIER COPIÉ depuis shared/cm-core/types-notifications.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { Platform } from './types.ts'

export type Level = 'critique' | 'important' | 'info'
/** `kind` : ligne de la cloche (stable, lu par les apps déjà installées) ; le type exact est dans `data.pref`. */
export type NotifKind = 'published' | 'failed' | 'draft' | 'manual' | 'comments' | 'messages' | 'storage' | 'reconnect'
  | 'drafts_ready' | 'new_login' | 'invitation' | 'beta_signup' | 'protocut' | 'chain' | 'keyword_blocked' | 'paused' | 'meta_tester'
export type Channel = 'phone' | 'web' | 'email'
export type AccountMode = 'default' | 'important' | 'none' | 'custom'
export interface NotifAccount {
  key: string; platform: Platform; id: number; name: string | null; avatar_url: string | null; org_id: number | null
  needs_reconnect: boolean; mode: AccountMode; off: string[]
  /** Types que ce compte peut produire (ceux qu'on règle par compte). */
  types: string[]
}
export interface NotifPhone { id: number; name: string | null; platform: string | null; enabled: boolean; push: boolean; last_used_at: string | null; current: boolean }
export interface NotifBrowser { id: number; label: string; enabled: boolean; created_at: string | null; last_used_at: string | null; current: boolean }
export interface NotifSettingsPatch {
  prefs?: Record<string, Partial<Record<Channel, boolean>>>
  accounts?: Record<string, { mode: AccountMode; off: string[] } | null>
  devices?: { kind: 'phone' | 'browser'; id: number; enabled: boolean }[]
}
