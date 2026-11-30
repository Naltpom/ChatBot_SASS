// FICHIER COPIÉ depuis shared/cm-core/accounts.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { applyFilter, filterChips, isDisconnected, parseAccountKey, problemOf, sortAccounts, stateOf, type AccountLike } from './accounts.ts'

const acc = (platform: AccountLike['platform'], id: number, name: string, extra: Partial<AccountLike> = {}): AccountLike =>
  ({ platform, id, name, needs_reconnect: false, mode: 'api', stats: null, ...extra })

test('états d\'un compte : déconnecté, expiré, droits à mettre à jour, connecté', () => {
  assert.equal(stateOf(acc('tiktok', 1, 'a', { status: 'disconnected', needs_reconnect: true })).label, 'Déconnecté')
  assert.equal(stateOf(acc('tiktok', 1, 'a', { needs_reconnect: true })).label, 'Expiré · à reconnecter')
  assert.equal(stateOf(acc('youtube', 1, 'a', { missing_scopes: ['x'] })).label, 'Droits à mettre à jour')
  assert.equal(stateOf(acc('tiktok', 1, 'a')).label, 'Connecté')
  assert.equal(problemOf(acc('tiktok', 1, 'a', { status: 'disconnected', needs_reconnect: true })), null)
  assert.ok(isDisconnected({ status: 'disconnected' }))
})

test('tri : à traiter, puis plateforme et nom, déconnectés à la fin', () => {
  const list = [acc('instagram', 1, 'zeta'), acc('tiktok', 2, '@Élodie'), acc('threads', 3, 'gone', { status: 'disconnected' }),
    acc('youtube', 4, 'alpha', { needs_reconnect: true })]
  assert.deepEqual(sortAccounts(list).map(a => a.id), [4, 2, 1, 3])
  assert.deepEqual(filterChips(list).map(c => c.value), ['all', 'todo', 'tiktok', 'youtube', 'instagram', 'threads'])
  assert.deepEqual(applyFilter(list, 'all', '@elo').map(a => a.id), [2])
  assert.deepEqual(parseAccountKey('threads:12'), { platform: 'threads', id: 12 })
})
