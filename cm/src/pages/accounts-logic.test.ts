import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account } from '../api'
import { chipPlatforms, connectChoices, connectEnabled } from './accounts-logic.ts'
// Règles communes avec l'app (tri, états, filtres, sections, sélection en lot, groupes) : testées avec core/accounts.ts
// (shared/cm-core/accounts.test.ts). Ici, ce qui est propre au site.

const acc = (platform: Account['platform'], id: number, name: string, extra: Partial<Account> = {}): Account => ({
  platform, id, name, avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null, mode: 'api',
  stats: null, ...extra,
})

test('connexion : Threads et Facebook seulement quand /config les ouvre', () => {
  const base = { tiktok: true, youtube: false, instagram_api: true }
  assert.deepEqual(connectChoices(base), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(connectChoices({ ...base, threads: true, facebook: false }), ['tiktok', 'youtube', 'instagram', 'threads'])
  assert.deepEqual(connectChoices({ ...base, threads: true, facebook: true }), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.equal(connectEnabled(base, 'youtube'), false)
  assert.equal(connectEnabled(base, 'instagram'), true)
  assert.equal(connectEnabled({ ...base, facebook: true }, 'facebook'), true)
  assert.equal(connectEnabled(null, 'tiktok'), false)
  assert.deepEqual(connectChoices(null), ['tiktok', 'youtube', 'instagram'])
})

test('pastilles de plateforme : Threads et Facebook seulement avec un compte', () => {
  assert.deepEqual(chipPlatforms([]), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(chipPlatforms([acc('facebook', 1, 'p')]), ['tiktok', 'youtube', 'instagram', 'facebook'])
})
