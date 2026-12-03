// FICHIER COPIÉ depuis shared/cm-core/api-notifications.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Notifications : la cloche (centre de notifications) et les réglages d'une personne (les mêmes sur tous ses
// appareils). Types des réponses et appels, communs au site (cm/src/api/notifications.ts) et à l'app
// (mobile/src/lib/api.ts, api-notifications.ts) : chaque projet passe son transport (`notificationsCalls({ call,
// callPage })`). Restent dans chaque projet : les notifications du navigateur (Web Push, site) et l'inscription du
// téléphone (/api/cm/mobile/push, app). Contrats : api/src/routers/cm_notifications.py.
// Source unique : shared/cm-core/ (voir accounts.ts). Ni DOM ni React ici.
import { jsonInit, type Transport } from './api-base.ts'
import type { Platform } from './platforms.ts'

// ---- Cloche
/** `kind` : ligne de la cloche (stable, lu par les apps déjà installées) ; le type exact est dans `data.pref`. */
export type NotifKind = 'published' | 'failed' | 'draft' | 'manual' | 'comments' | 'messages' | 'storage' | 'reconnect'
  | 'drafts_ready' | 'new_login' | 'invitation' | 'beta_signup' | 'protocut'
export interface Notif {
  id: number; kind: NotifKind; title: string; body: string | null; read: boolean; created_at: string
  /** Type coupé partout pour ce compte : reste dans l'historique, ne compte pas dans la pastille. */
  muted?: boolean
  data: {
    link?: string; platform?: Platform; post_id?: number; comment_id?: number; account_id?: number; video_id?: number
    type?: string; pref?: string
  }
}

// ---- Réglages (page Notifications)
export type Channel = 'phone' | 'web' | 'email'
export type AccountMode = 'default' | 'important' | 'none' | 'custom'
export type Level = 'critique' | 'important' | 'info'
export interface NotifType {
  key: string; label: string; description: string; category: string; level: Level
  platforms: Platform[] | null; account_scoped: boolean; email_offered: boolean; always: string[]
  /** Canaux proposés pour ce type (pas d'e-mail : absent). `locked` : impossible à couper. */
  channels: Partial<Record<Channel, { on: boolean; locked: boolean }>>
}
export interface NotifAccount {
  key: string; platform: Platform; id: number; name: string | null; avatar_url: string | null; org_id: number | null
  needs_reconnect: boolean; mode: AccountMode; off: string[]
  /** Types que ce compte peut produire (ceux qu'on règle par compte). */
  types: string[]
}
export interface NotifPhone { id: number; name: string | null; platform: string | null; enabled: boolean; push: boolean; last_used_at: string | null; current: boolean }
export interface NotifBrowser { id: number; label: string; enabled: boolean; created_at: string | null; last_used_at: string | null; current: boolean }
export interface NotifSettings {
  types: NotifType[]
  categories: { key: string; label: string }[]
  accounts: NotifAccount[]
  devices: { phones: NotifPhone[]; browsers: NotifBrowser[] }
  email: string
  language: { setting: string; effective: 'fr' | 'en' }
  web_push: boolean
}
export interface NotifSettingsPatch {
  prefs?: Record<string, Partial<Record<Channel, boolean>>>
  accounts?: Record<string, { mode: AccountMode; off: string[] } | null>
  devices?: { kind: 'phone' | 'browser'; id: number; enabled: boolean }[]
}

/** Appareil qui lit les réglages, marqué « Ce navigateur » / « Ce téléphone » dans la liste : le site le désigne par
 *  l'abonnement Web Push du navigateur (?endpoint=), l'app par le `device_id` du téléphone (rendu par GET
 *  /api/cm/mobile/push) dans l'en-tête X-Chapote-Device, jamais par son jeton. Sans valeur, rien n'est envoyé. */
export type NotifIdent = { endpoint?: string | null } | { deviceId?: string | number | null }
export function notifSettingsRequest(ident: NotifIdent = {}): { path: string; headers: Record<string, string> } {
  const endpoint = 'endpoint' in ident ? ident.endpoint : null
  const deviceId = 'deviceId' in ident ? ident.deviceId : null
  return {
    path: `/api/cm/notifications/settings${endpoint ? `?endpoint=${encodeURIComponent(endpoint)}` : ''}`,
    headers: deviceId ? { 'X-Chapote-Device': String(deviceId) } : {},
  }
}

/** Appels des notifications, sur le transport du projet. */
export function notificationsCalls(t: Transport) {
  return {
    getNotifications: () => t.call<{ items: Notif[]; unread: number }>('/api/cm/notifications'),
    /** Sans `ids` : toutes. */
    readNotifications: (ids?: number[]) => t.call<{ ok: boolean; unread: number }>('/api/cm/notifications/read', jsonInit('POST', ids ? { ids } : {})),
    getNotifSettings: (ident?: NotifIdent) => {
      const { path, headers } = notifSettingsRequest(ident)
      return t.call<NotifSettings>(path, { headers })
    },
    patchNotifSettings: (body: NotifSettingsPatch, ident?: NotifIdent) => {
      const { path, headers } = notifSettingsRequest(ident)
      return t.call<NotifSettings>(path, { ...jsonInit('PATCH', body), headers })
    },
  }
}
