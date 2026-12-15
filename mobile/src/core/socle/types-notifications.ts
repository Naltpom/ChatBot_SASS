// FICHIER COPIÉ depuis shared/cm-core/socle/types-notifications.ts : ne le modifiez pas ici (node shared/sync.mjs).
import type { NotifLink, NotifState } from './notifications.ts'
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

export interface Notif {
  id: number; kind: NotifKind; title: string; body: string | null; read: boolean; created_at: string
  /** Type coupé partout pour ce compte : reste dans l'historique, ne compte pas dans la pastille. */
  muted?: boolean
  state?: NotifState
  closed_at?: string | null
  /** `links` : brut du serveur, à lire par `notifLinks` (filtre des adresses). */
  data: { link?: string; platform?: Platform; post_id?: number; comment_id?: number; account_id?: number; video_id?: number; type?: string; pref?: string
    links?: Pick<NotifLink, 'label' | 'url'>[] }
}

export interface NotifType {
  key: string; label: string; description: string; category: string; level: Level
  platforms: Platform[] | null; account_scoped: boolean; email_offered: boolean; always: string[]
  /** Canaux proposés pour ce type (pas d'e-mail : absent). `locked` : impossible à couper. */
  channels: Partial<Record<Channel, { on: boolean; locked: boolean }>>
}

export interface NotifSettings {
  types: NotifType[]
  categories: { key: string; label: string }[]
  accounts: NotifAccount[]
  devices: { phones: NotifPhone[]; browsers: NotifBrowser[] }
  email: string
  language: { setting: string; effective: 'fr' | 'en' }
  web_push: boolean
}
