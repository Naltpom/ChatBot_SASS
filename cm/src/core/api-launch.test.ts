// FICHIER COPIÉ depuis shared/cm-core/api-launch.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Lancement : chemins, méthodes et corps EXACTS (transport factice) ; la langue affichée part avec le questionnaire.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { LAUNCH_STATUS_PATH, launchCalls } from './api-launch.ts'

test('lancement : état, ma demande, questionnaire (avec la langue), quitter la liste', async () => {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  let lang = 'fr'
  const api = launchCalls(t, () => lang)
  await api.getLaunchStatus()
  await api.getLaunchMe()
  await api.saveBetaForm({ role: 'cm', step: 2 })
  lang = 'en'
  await api.saveBetaForm({ android: true, name: 'A', final: true })
  await api.leaveWaitlist()
  assert.equal(LAUNCH_STATUS_PATH, '/api/cm/launch/status')
  assert.deepEqual(sent, [
    ['GET', '/api/cm/launch/status', undefined],
    ['GET', '/api/cm/launch/me', undefined],
    ['PUT', '/api/cm/launch/me', '{"role":"cm","step":2,"lang":"fr"}'],
    ['PUT', '/api/cm/launch/me', '{"android":true,"name":"A","final":true,"lang":"en"}'],
    ['DELETE', '/api/cm/launch/me', undefined],
  ])
})
