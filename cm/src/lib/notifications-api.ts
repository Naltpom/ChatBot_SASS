// Notifications : la cloche (centre de notifications), les notifications du navigateur (Web Push) et les réglages
// d'une personne (les mêmes sur tous ses appareils). Contrats : api/src/cm/apps/espace/notifications/router.py.
import { call } from './api'
import { settingLang } from './i18n'
import type { AccountMode, Channel, Level, NotifAccount, NotifBrowser, NotifKind, NotifPhone, NotifSettingsPatch } from '../core/socle/types-notifications.ts'
import type { Notif, NotifType } from '../core/socle/types-notifications.ts'
import type { NotifSettings } from '../core/socle/types-notifications.ts'
export type { NotifSettings }
export type { Notif, NotifType }
export type { AccountMode, Channel, Level, NotifAccount, NotifBrowser, NotifKind, NotifPhone, NotifSettingsPatch }

/** Langue que l'API enregistre pour les notifications et les e-mails : celle du réglage (« Automatique » comprise),
 *  jamais celle qu'impose l'adresse d'une page publique anglaise. */
const settingHeaders = () => ({ 'X-Chapote-Lang': settingLang() })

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

const ep = (endpoint?: string | null) => (endpoint ? `?endpoint=${encodeURIComponent(endpoint)}` : '')
/** `endpoint` : abonnement de ce navigateur, pour le marquer « Ce navigateur » dans la liste. */
export const getNotifSettings = (endpoint?: string | null) => call<NotifSettings>(`/api/cm/notifications/settings${ep(endpoint)}`)
export const patchNotifSettings = (body: NotifSettingsPatch, endpoint?: string | null) =>
  call<NotifSettings>(`/api/cm/notifications/settings${ep(endpoint)}`, { method: 'PATCH', body: JSON.stringify(body) })
