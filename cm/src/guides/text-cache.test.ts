import { test } from 'node:test'
import assert from 'node:assert/strict'
import { textCache } from './text-cache.ts'

test('textCache : null avant chargement, un seul appel pour des demandes simultanées, texte gardé', async () => {
  let calls = 0
  const cache = textCache({ a: async () => { calls++; return 'texte a' } })
  assert.equal(cache.get('a'), null)
  const [x, y] = await Promise.all([cache.load('a'), cache.load('a')])
  assert.equal(x, 'texte a')
  assert.equal(y, 'texte a')
  assert.equal(cache.get('a'), 'texte a')
  await cache.load('a')
  assert.equal(calls, 1)
})

test('textCache : un échec se retente, une clé inconnue est refusée', async () => {
  let fail = true
  const cache = textCache({ a: async () => { if (fail) throw new Error('réseau'); return 'ok' } })
  await assert.rejects(cache.load('a'), /réseau/)
  assert.equal(cache.get('a'), null)
  fail = false
  assert.equal(await cache.load('a'), 'ok')
  await assert.rejects(cache.load('b'), /texte inconnu : b/)
})
