// Réglages des notifications d'une personne (les mêmes sur tous ses appareils) : page Réglages → Notifications.
// Contrats : api/src/cm/apps/espace/notifications/router.py (GET / PATCH /api/cm/notifications/settings). Ce téléphone est
// reconnu par son `device_id` (rendu par GET /api/cm/mobile/push) dans l'en-tête X-Chapote-Device, jamais par
// son jeton.
import { call } from './http'
import type { AccountMode, Channel, NotifAccount, NotifBrowser, NotifPhone, NotifSettingsPatch } from '../core/socle/types-notifications.ts'
import type { NotifType } from '../core/socle/types-notifications.ts'
import type { NotifSettings } from '../core/socle/types-notifications.ts'
export type { NotifSettings }
export type { NotifType }
export type { AccountMode, Channel, NotifAccount, NotifBrowser, NotifPhone, NotifSettingsPatch }

const headers = (deviceId?: number | null): Record<string, string> => (deviceId ? { 'X-Chapote-Device': String(deviceId) } : {})
export const getNotifSettings = (deviceId?: number | null) =>
  call<NotifSettings>('/api/cm/notifications/settings', { headers: headers(deviceId) })
export const patchNotifSettings = (body: NotifSettingsPatch, deviceId?: number | null) =>
  call<NotifSettings>('/api/cm/notifications/settings', { method: 'PATCH', body: JSON.stringify(body), headers: headers(deviceId) })
