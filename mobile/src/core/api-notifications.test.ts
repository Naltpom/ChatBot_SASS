// FICHIER COPIÉ depuis shared/cm-core/api-notifications.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Notifications : chemins, méthodes, corps et en-têtes EXACTS (transport factice) ; chaque projet garde sa façon de
// désigner l'appareil courant (?endpoint= sur le site, X-Chapote-Device dans l'app).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { notificationsCalls, notifSettingsRequest } from './api-notifications.ts'

function fake() {
  const sent: [string, string, string | undefined, Record<string, string> | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body, init?.headers]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: notificationsCalls(t), sent }
}

test('cloche : liste et lu (toutes, ou certaines)', async () => {
  const { api, sent } = fake()
  await api.getNotifications()
  await api.readNotifications()
  await api.readNotifications([1, 2])
  assert.deepEqual(sent, [
    ['GET', '/api/cm/notifications', undefined, undefined],
    ['POST', '/api/cm/notifications/read', '{}', undefined],
    ['POST', '/api/cm/notifications/read', '{"ids":[1,2]}', undefined],
  ])
})

test('réglages : le site par ?endpoint=, l’app par X-Chapote-Device, rien sans appareil', async () => {
  const { api, sent } = fake()
  await api.getNotifSettings()
  await api.getNotifSettings({ endpoint: 'https://push.example/a b' })
  await api.getNotifSettings({ deviceId: 12 })
  await api.patchNotifSettings({ prefs: { failed: { email: false } } }, { endpoint: null })
  await api.patchNotifSettings({ devices: [] }, { deviceId: 12 })
  assert.deepEqual(sent, [
    ['GET', '/api/cm/notifications/settings', undefined, {}],
    ['GET', '/api/cm/notifications/settings?endpoint=https%3A%2F%2Fpush.example%2Fa%20b', undefined, {}],
    ['GET', '/api/cm/notifications/settings', undefined, { 'X-Chapote-Device': '12' }],
    ['PATCH', '/api/cm/notifications/settings', '{"prefs":{"failed":{"email":false}}}', {}],
    ['PATCH', '/api/cm/notifications/settings', '{"devices":[]}', { 'X-Chapote-Device': '12' }],
  ])
  assert.deepEqual(notifSettingsRequest({ deviceId: null }), { path: '/api/cm/notifications/settings', headers: {} })
})
