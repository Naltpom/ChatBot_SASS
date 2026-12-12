// Notifications : la cloche (centre de notifications), les notifications du navigateur (Web Push) et les réglages
// d'une personne (les mêmes sur tous ses appareils). Contrats : api/src/routers/cm_notifications.py.
import { call, type Platform } from '../api'
import type { NotifLink, NotifState } from '../core/notifications'
import { settingLang } from '../i18n'
import type { AccountMode, Channel, Level, NotifAccount, NotifBrowser, NotifKind, NotifPhone, NotifSettingsPatch } from '../core/types-notifications.ts'
export type { AccountMode, Channel, Level, NotifAccount, NotifBrowser, NotifKind, NotifPhone, NotifSettingsPatch }

/** Langue que l'API enregistre pour les notifications et les e-mails : celle du réglage (« Automatique » comprise),
 *  jamais celle qu'impose l'adresse d'une page publique anglaise. */
const settingHeaders = () => ({ 'X-Chapote-Lang': settingLang() })

// ---- Cloche
export interface Notif {
  id: number; kind: NotifKind; title: string; body: string | null; read: boolean; created_at: string
  /** Type coupé partout pour ce compte : reste dans l'historique, ne compte pas dans la pastille. */
  muted?: boolean
  state?: NotifState
  closed_at?: string | null
  /** `links` : brut du serveur, à lire par `notifLinks` (filtre des adresses). */
  data: { link?: string; platform?: Platform; post_id?: number; comment_id?: number; account_id?: number; type?: string; pref?: string
    links?: Pick<NotifLink, 'label' | 'url'>[] }
}
export const getNotifications = () => call<{ items: Notif[]; unread: number }>('/api/cm/notifications', { headers: settingHeaders() })
/** Sans `ids` : toutes. */
export const readNotifications = (ids?: number[]) =>
  call<{ ok: boolean; unread: number }>('/api/cm/notifications/read', { method: 'POST', body: JSON.stringify(ids ? { ids } : {}) })

// ---- Notifications du navigateur (Web Push)
export const getWebPushKey = () => call<{ key: string | null }>('/api/cm/web-push/key')
/** Enregistre ce navigateur ; `id` : sa ligne dans les réglages, `receive` : « Recevoir ici ». */
export const putWebPush = (subscription: PushSubscriptionJSON) =>
  call<{ enabled: boolean; id: number; receive: boolean }>('/api/cm/web-push', { method: 'PUT', body: JSON.stringify({ subscription }), headers: settingHeaders() })
export const deleteWebPush = (endpoint: string) =>
  call<unknown>(`/api/cm/web-push?endpoint=${encodeURIComponent(endpoint)}`, { method: 'DELETE' })

// ---- Réglages (page Notifications)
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
const ep = (endpoint?: string | null) => (endpoint ? `?endpoint=${encodeURIComponent(endpoint)}` : '')
/** `endpoint` : abonnement de ce navigateur, pour le marquer « Ce navigateur » dans la liste. */
export const getNotifSettings = (endpoint?: string | null) => call<NotifSettings>(`/api/cm/notifications/settings${ep(endpoint)}`)
export const patchNotifSettings = (body: NotifSettingsPatch, endpoint?: string | null) =>
  call<NotifSettings>(`/api/cm/notifications/settings${ep(endpoint)}`, { method: 'PATCH', body: JSON.stringify(body) })
