import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account, Group } from '../../lib/api'
import { accountKind, akey, claimToken, CONNECT_HINT, connectEnabled, filterAccounts, groupsOf, offeredPlatforms } from './logic.ts'
// Règles communes avec le site (tri, états, filtres, sections, sélection en lot, groupes) : testées avec core/accounts.ts
// (shared/cm-core/accounts.test.ts). Ici, ce qui est propre à l'app.

const acc = (platform: Account['platform'], id: number, name: string, followers = 0, extra: Partial<Account> = {}): Account => ({
  platform, id, name, avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null, mode: 'api',
  stats: { followers, views: null, likes: null, videos: null, updated_at: null, error: null }, ...extra,
})
const accounts = [acc('tiktok', 1, 'Ghost Hands', 100), acc('youtube', 2, 'Élodie', 50), acc('instagram', 3, 'piano.fr', 0, { username: 'piano.fr' })]
const group: Group = { id: 9, name: 'Ghost', color: 'blue', accounts: [{ platform: 'tiktok', id: 1 }, { platform: 'youtube', id: 2 }, { platform: 'tiktok', id: 99 }] }

test('groups', () => {
  assert.deepEqual(groupsOf([group], accounts[0]).map(g => g.id), [9])
  assert.deepEqual(groupsOf([group], accounts[2]), [])
})

test('filterAccounts ignores case and accents', () => {
  assert.deepEqual(filterAccounts(accounts, 'elo').map(a => a.id), [2])
  assert.deepEqual(filterAccounts(accounts, 'PIANO').map(a => a.id), [3])
  assert.deepEqual(filterAccounts(accounts, 'youtube').map(a => a.id), [2])
  assert.equal(filterAccounts(accounts, ' ').length, 3)
})

test('connectEnabled', () => {
  const cfg = { tiktok: true, youtube: false, instagram_api: true }
  assert.equal(connectEnabled(cfg, 'tiktok'), true)
  assert.equal(connectEnabled(cfg, 'youtube'), false)
  assert.equal(connectEnabled(null, 'instagram'), false)
  assert.equal(connectEnabled(cfg, 'threads'), false)                      // serveur plus ancien : pas de champ
  assert.equal(connectEnabled({ ...cfg, threads: true, facebook: false }, 'threads'), true)
  assert.equal(connectEnabled({ ...cfg, threads: true, facebook: false }, 'facebook'), false)
})

test('plateformes proposées : Threads et Facebook seulement quand le serveur les ouvre', () => {
  const cfg = { tiktok: true, youtube: true, instagram_api: false }
  assert.deepEqual(offeredPlatforms(cfg), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(offeredPlatforms({ ...cfg, threads: true, facebook: true }), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(offeredPlatforms(null), ['tiktok', 'youtube', 'instagram'])
})

test('nature du compte : profil Threads, Page Facebook', () => {
  assert.equal(accountKind({ platform: 'threads' }), 'Profil Threads')
  assert.equal(accountKind({ platform: 'facebook', category: 'Musicien' }), 'Page Facebook')
  assert.equal(accountKind({ platform: 'tiktok' }), null)
})

test('claimToken reads the account_taken error', () => {
  assert.equal(claimToken({ data: { code: 'account_taken', claim_token: 'tok' } }), 'tok')
  assert.equal(claimToken({ data: { code: 'other' } }), null)
  assert.equal(claimToken(new Error('x')), null)
  assert.equal(claimToken(null), null)
})

test('clé d’un compte et astuce de connexion de chaque plateforme', () => {
  assert.equal(akey('threads', 12), 'threads:12')
  assert.deepEqual(Object.keys(CONNECT_HINT), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
})
