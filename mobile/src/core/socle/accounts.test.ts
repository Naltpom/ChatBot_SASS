// FICHIER COPIÉ depuis shared/cm-core/socle/accounts.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { applyFilter, drawerChoices, filterChips, isDisconnected, joinableGroups, parseAccountKey, problemOf, sortAccounts, stateOf, type AccountLike } from './accounts.ts'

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
  // Mes Instagram (mon tiroir, null), celui de la personne 16 partagé avec moi (-16).
  const ig = [
    { org_id: -16, mine: false, owner: 'Meta Review' },
    { org_id: null, mine: true, owner: null },
    { org_id: null, mine: true },
  ]
  assert.deepEqual(drawerChoices(ig), [
    { org: null, mine: true, owner: null },               // à moi, en tête
    { org: -16, mine: false, owner: 'Meta Review' },
  ])
  assert.deepEqual(drawerChoices([{ org_id: -16, mine: false, owner: 'Meta Review' }, { org_id: null }]).map(d => [d.org, d.mine]), [[null, true], [-16, false]])
  assert.deepEqual(drawerChoices([]), [])
})

test('groupes où ranger un compte depuis sa fiche : admin, même propriétaire, pas déjà dedans', () => {
  const g = (id: number, org: number | null, accounts: { platform: AccountLike['platform']; id: number }[], can_share = true) => ({ id, org_id: org, accounts, can_share })
  const groups = [g(1, null, [{ platform: 'tiktok', id: 5 }]), g(2, null, []), g(3, -7, []), g(4, null, [], false)]
  assert.deepEqual(joinableGroups(groups, [{ platform: 'tiktok', id: 5, org_id: null }]).map(x => x.id), [2])
  assert.deepEqual(joinableGroups(groups, [{ platform: 'tiktok', id: 9, org_id: -7 }]).map(x => x.id), [3])
  assert.deepEqual(joinableGroups(groups, [{ platform: 'tiktok', id: 5 }, { platform: 'youtube', id: 1 }]).map(x => x.id), [1, 2])
  assert.deepEqual(joinableGroups(groups, []), [])
})
