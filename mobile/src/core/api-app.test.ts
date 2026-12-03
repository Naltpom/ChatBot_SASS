// FICHIER COPIÉ depuis shared/cm-core/api-app.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Appels de l'application : chemins, méthodes et corps EXACTS (transport factice) ; nouveautés du site ou de l'app,
// avis avec ce que le client dit de lui-même, version de l'API absente = null.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { CallInit, Transport } from './api-base.ts'
import { appCalls } from './api-app.ts'

function fake(newsPlatform: 'web' | 'app', reply: (path: string) => unknown = () => ({})) {
  const sent: [string, string, string | undefined][] = []
  const t: Transport = {
    call: async <T>(path: string, init?: CallInit) => { sent.push([init?.method ?? 'GET', path, init?.body]); return reply(path) as T },
    callPage: async <T>(path: string) => { sent.push(['PAGE', path, undefined]); return { items: [] as T[], next: null } },
  }
  return { api: appCalls(t, { newsPlatform, client: () => ({ platform: newsPlatform === 'web' ? 'web' : 'ios', app_version: '1.2' }) }), sent }
}

test('configuration, tiroirs, légal, nouveautés du site, avis, profil', async () => {
  const { api, sent } = fake('web')
  await api.getConfig()
  await api.getSpaces()
  await api.getLegalPending()
  await api.acceptLegal([3, 4])
  await api.getNews()
  await api.getNewsUnseen()
  await api.markNewsSeen()
  await api.sendGeneralFeedback('Super')
  await api.getProfile()
  await api.patchAppearance({ palette: 'ocean' })
  assert.deepEqual(sent, [
    ['GET', '/api/cm/config', undefined],
    ['GET', '/api/cm/spaces', undefined],
    ['GET', '/api/cm/legal/pending', undefined],
    ['POST', '/api/cm/legal/accept', '{"ids":[3,4]}'],
    ['GET', '/api/cm/changelog?platform=web', undefined],
    ['GET', '/api/cm/changelog/unseen?platform=web', undefined],
    ['POST', '/api/cm/changelog/seen', undefined],
    ['POST', '/api/cm/mobile/feedback', '{"context":"general","text":"Super","client":{"platform":"web","app_version":"1.2"}}'],
    ['GET', '/api/cm/profile', undefined],
    ['PATCH', '/api/cm/profile', '{"palette":"ocean"}'],
  ])
})

test('app : nouveautés de l’app et avis d’abandon (texte vide non envoyé)', async () => {
  const { api, sent } = fake('app')
  await api.getNews()
  await api.getNewsUnseen()
  await api.sendAbandonFeedback('when')
  await api.sendAbandonFeedback('other', 'Trop long')
  assert.deepEqual(sent, [
    ['GET', '/api/cm/changelog?platform=app', undefined],
    ['GET', '/api/cm/changelog/unseen?platform=app', undefined],
    ['POST', '/api/cm/mobile/feedback', '{"context":"new_post_abandon","reason":"when","client":{"platform":"ios","app_version":"1.2"}}'],
    ['POST', '/api/cm/mobile/feedback', '{"context":"new_post_abandon","reason":"other","text":"Trop long","client":{"platform":"ios","app_version":"1.2"}}'],
  ])
})

test('version de l’API : son numéro, null si elle ne répond pas', async () => {
  assert.equal(await fake('web', () => ({ version: 'v1.1.2' })).api.getApiVersion(), 'v1.1.2')
  const t: Transport = { call: async () => { throw new Error('réseau') }, callPage: async () => ({ items: [], next: null }) }
  assert.equal(await appCalls(t, { newsPlatform: 'web', client: () => ({ platform: 'web' }) }).getApiVersion(), null)
})
