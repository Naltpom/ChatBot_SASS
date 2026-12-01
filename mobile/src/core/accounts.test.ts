// FICHIER COPIÉ depuis shared/cm-core/accounts.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { applyFilter, drawerChoices, filterChips, isDisconnected, parseAccountKey, problemOf, sortAccounts, stateOf, type AccountLike } from './accounts.ts'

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

test('mots-clés : « Mes comptes » se lit sur le compte, pas sur l\'identifiant du tiroir', () => {
  // Nathan avant la migration : ses Instagram dans l'équipe 3 (à lui), celui de l'équipe 4 partagé avec lui.
  const ig = [
    { org_id: 4, mine: false, owner: 'Meta Review' },
    { org_id: 3, mine: true, owner: null },
    { org_id: 3, mine: true },
  ]
  assert.deepEqual(drawerChoices(ig), [
    { org: 3, mine: true, owner: null },                  // à moi, en tête, même avec un identifiant d'équipe
    { org: 4, mine: false, owner: 'Meta Review' },
  ])
  // Après la migration : mon tiroir (null) et celui de la personne 16 (-16).
  assert.deepEqual(drawerChoices([{ org_id: -16, mine: false, owner: 'Meta Review' }, { org_id: null }]).map(d => [d.org, d.mine]), [[null, true], [-16, false]])
  assert.deepEqual(drawerChoices([]), [])
})
