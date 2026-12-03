// Notifications : la cloche (centre de notifications), les notifications du navigateur (Web Push) et les réglages
// d'une personne (les mêmes sur tous ses appareils). Contrats : api/src/routers/cm_notifications.py. Types et appels
// de la cloche et des réglages communs avec l'app (core/api-notifications.ts) : ce navigateur y est désigné par son
// abonnement Web Push (`{ endpoint }`, marqué « Ce navigateur » dans la liste).
import { call, callPage } from '../api'
import { notificationsCalls } from '../core/api-notifications.ts'

export type {
  AccountMode, Channel, Level, Notif, NotifAccount, NotifBrowser, NotifKind, NotifPhone, NotifSettings, NotifSettingsPatch, NotifType,
} from '../core/api-notifications.ts'
export const { getNotifications, readNotifications, getNotifSettings, patchNotifSettings } = notificationsCalls({ call, callPage })

// ---- Notifications du navigateur (Web Push)
export const getWebPushKey = () => call<{ key: string | null }>('/api/cm/web-push/key')
/** Enregistre ce navigateur ; `id` : sa ligne dans les réglages, `receive` : « Recevoir ici ». La langue affichée
 *  (« Automatique » comprise) part avec l'en-tête X-Chapote-Lang de chaque appel. */
export const putWebPush = (subscription: PushSubscriptionJSON) =>
  call<{ enabled: boolean; id: number; receive: boolean }>('/api/cm/web-push', { method: 'PUT', body: JSON.stringify({ subscription }) })
export const deleteWebPush = (endpoint: string) =>
  call<unknown>(`/api/cm/web-push?endpoint=${encodeURIComponent(endpoint)}`, { method: 'DELETE' })
