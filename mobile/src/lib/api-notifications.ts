// Réglages des notifications d'une personne (les mêmes sur tous ses appareils) : page Réglages → Notifications.
// Contrats : api/src/routers/cm_notifications.py (GET / PATCH /api/cm/notifications/settings). Ce téléphone est
// reconnu par son `device_id` (rendu par GET /api/cm/mobile/push) dans l'en-tête X-Chapote-Device, jamais par
// son jeton.
import type { Platform } from './api'
import { call } from './http'
import type { AccountMode, Channel, NotifAccount, NotifBrowser, NotifPhone, NotifSettingsPatch } from '../core/types-notifications.ts'
export type { AccountMode, Channel, NotifAccount, NotifBrowser, NotifPhone, NotifSettingsPatch }

export interface NotifType {
  key: string; label: string; description: string; category: string; level: 'critique' | 'important' | 'info'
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

const headers = (deviceId?: number | null): Record<string, string> => (deviceId ? { 'X-Chapote-Device': String(deviceId) } : {})
export const getNotifSettings = (deviceId?: number | null) =>
  call<NotifSettings>('/api/cm/notifications/settings', { headers: headers(deviceId) })
export const patchNotifSettings = (body: NotifSettingsPatch, deviceId?: number | null) =>
  call<NotifSettings>('/api/cm/notifications/settings', { method: 'PATCH', body: JSON.stringify(body), headers: headers(deviceId) })
