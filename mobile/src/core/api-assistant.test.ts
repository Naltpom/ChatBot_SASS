// FICHIER COPIÉ depuis shared/cm-core/api-assistant.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels de l'assistant (accord IA, permissions) : chemins, méthodes et corps EXACTS d'avant la mise en commun
// (transport factice).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { ASSISTANT_TOKEN_PATH, assistantCalls } from './api-assistant.ts'

function fake() {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return {} as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: assistantCalls(t), sent }
}

test('assistant : public, état, accord, permissions, effacement', async () => {
  const { api, sent } = fake()
  await api.getAiPublic()
  await api.getAiStatus()
  await api.putAiConsent({ enabled: true, stats: true, source: 'mobile' })
  await api.putAiConsent({ excluded_accounts: ['tiktok:2'], source: 'profil' })
  await api.putAiPermissions('instagram', 5, { stats: true, planning: false, captions: true })
  await api.eraseAiConversations()
  assert.deepEqual(sent, [
    ['GET', '/api/cm/assistant/public', undefined],
    ['GET', '/api/cm/assistant/status', undefined],
    ['PUT', '/api/cm/assistant/consent', '{"enabled":true,"stats":true,"source":"mobile"}'],
    ['PUT', '/api/cm/assistant/consent', '{"excluded_accounts":["tiktok:2"],"source":"profil"}'],
    ['PUT', '/api/cm/assistant/accounts/instagram/5/permissions', '{"stats":true,"planning":false,"captions":true}'],
    ['POST', '/api/cm/assistant/conversations/erase', undefined],
  ])
  assert.equal(ASSISTANT_TOKEN_PATH, '/api/cm/assistant/token')
})
