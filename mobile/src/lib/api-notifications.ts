// Réglages des notifications d'une personne (les mêmes sur tous ses appareils) : page Réglages → Notifications.
// Types et appels communs avec le site (core/api-notifications.ts) ; ce téléphone y est désigné par son `device_id`
// (rendu par GET /api/cm/mobile/push), passé en `{ deviceId }` et envoyé dans l'en-tête X-Chapote-Device, jamais par
// son jeton. La cloche : ./api.ts.
import { call, callPage } from './http'
import { notificationsCalls } from '../core/api-notifications.ts'

export type {
  AccountMode, Channel, Level, NotifAccount, NotifBrowser, NotifPhone, NotifSettings, NotifSettingsPatch, NotifType,
} from '../core/api-notifications.ts'
export const { getNotifSettings, patchNotifSettings } = notificationsCalls({ call, callPage })
