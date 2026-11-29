import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account, Group } from '../../lib/api'
import {
  applyFilter, claimToken, connectEnabled, filterAccounts, filterChips, groupBody, groupsOf, initiallyOpen, isEmail, listTools, matches,
  parseAccountKey, parseKey, personLine, problemOf, scopeText, sectionsOf, shareDoneText, sortAccounts, stateOf, toggleIn,
} from './logic.ts'

const acc = (platform: Account['platform'], id: number, name: string, followers = 0, extra: Partial<Account> = {}): Account => ({
  platform, id, name, avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null, mode: 'api',
  stats: { followers, views: null, likes: null, videos: null, updated_at: null, error: null }, ...extra,
})
const accounts = [acc('tiktok', 1, 'Ghost Hands', 100), acc('youtube', 2, 'Élodie', 50), acc('instagram', 3, 'piano.fr', 0, { username: 'piano.fr' })]
const group: Group = { id: 9, name: 'Ghost', color: 'blue', accounts: [{ platform: 'tiktok', id: 1 }, { platform: 'youtube', id: 2 }, { platform: 'tiktok', id: 99 }] }

test('account state priority', () => {
  assert.equal(stateOf({ ...acc('tiktok', 1, 'a'), needs_reconnect: true, mode: 'routine' }).label, 'À reconnecter')
  assert.equal(stateOf({ ...acc('tiktok', 1, 'a'), mode: 'routine' }).tone, 'muted')
  assert.equal(stateOf(acc('instagram', 1, 'a', 0, { missing_scopes: ['x'] })).label, 'Permissions à donner')
  assert.equal(stateOf(acc('tiktok', 1, 'a', 0, { stats: { error: 'x' } as Account['stats'] })).label, 'Relevé en échec')
  assert.equal(stateOf(acc('tiktok', 1, 'a')).tone, 'ok')
})

test('accounts list: problems first, then platform and name', () => {
  const list = [
    acc('instagram', 1, 'zeta'), acc('tiktok', 2, '@Élodie'), acc('youtube', 3, 'Alpha', 0, { missing_scopes: ['x'] }),
    acc('tiktok', 4, 'beta'), acc('instagram', 5, 'Omega', 0, { needs_reconnect: true }),
  ]
  assert.deepEqual(sortAccounts(list).map(a => a.id), [5, 3, 4, 2, 1])
  assert.equal(problemOf(list[4]), 'reconnect')
  assert.equal(problemOf(list[0]), null)
})

test('list tools by count, filter chips, search', () => {
  assert.deepEqual(listTools(5), { chips: false, search: false, sections: false })
  assert.deepEqual(listTools(15), { chips: true, search: true, sections: false })
  assert.deepEqual(listTools(50), { chips: true, search: true, sections: true })
  const tiktoks = [acc('tiktok', 1, 'a'), acc('tiktok', 2, 'b')]
  assert.deepEqual(filterChips(tiktoks).map(c => c.value), ['all'])
  const mixed = [...tiktoks, acc('instagram', 3, 'c', 0, { needs_reconnect: true })]
  assert.deepEqual(filterChips(mixed).map(c => [c.value, c.count, c.alert]), [['all', 3, false], ['todo', 1, true], ['tiktok', 2, false], ['instagram', 1, true]])
  assert.deepEqual(applyFilter(mixed, 'todo', '').map(a => a.id), [3])
  assert.deepEqual(applyFilter(mixed, 'tiktok', 'B').map(a => a.id), [2])
  assert.ok(matches(acc('tiktok', 1, 'Élodie.Piano'), '@elodie'))
  assert.ok(!matches(acc('tiktok', 1, 'x'), 'y'))
})

test('sections by group, then without group; by platform when no group', () => {
  const list = sortAccounts([acc('tiktok', 1, 'a'), acc('youtube', 2, 'b'), acc('instagram', 3, 'c'), acc('tiktok', 4, 'd', 0, { needs_reconnect: true })])
  const groups = [
    { id: 7, name: 'Zoé', color: null, accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'tiktok' as const, id: 4 }] },
    { id: 8, name: 'Client A', color: 'blue' as const, accounts: [{ platform: 'tiktok' as const, id: 1 }] },
  ]
  const s = sectionsOf(list, groups)
  assert.deepEqual(s.map(x => [x.key, x.accounts.map(a => a.id)]), [['g8', [1]], ['g7', [4, 1]], ['none', [2, 3]]])
  assert.deepEqual(sectionsOf(list, []).map(x => x.key), ['tiktok', 'youtube', 'instagram'])
  assert.equal(initiallyOpen(s).size, 3)
  assert.deepEqual(parseAccountKey('youtube:12'), { platform: 'youtube', id: 12 })
  assert.equal(parseAccountKey('youtube:x'), null)
})

test('groups', () => {
  assert.deepEqual(groupsOf([group], accounts[0]).map(g => g.id), [9])
  assert.deepEqual(groupsOf([group], accounts[2]), [])
  assert.deepEqual(groupBody('  Ghost ', 'red', ['tiktok:1', 'youtube:2']),
    { name: 'Ghost', color: 'red', accounts: [{ platform: 'tiktok', account_id: 1 }, { platform: 'youtube', account_id: 2 }] })
  assert.deepEqual(parseKey('instagram:3'), { platform: 'instagram', account_id: 3 })
  assert.deepEqual(toggleIn([1, 2], 2), [1])
  assert.deepEqual(toggleIn([1], 2), [1, 2])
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
})

test('claimToken reads the account_taken error', () => {
  assert.equal(claimToken({ data: { code: 'account_taken', claim_token: 'tok' } }), 'tok')
  assert.equal(claimToken({ data: { code: 'other' } }), null)
  assert.equal(claimToken(new Error('x')), null)
  assert.equal(claimToken(null), null)
})

test('people texts', () => {
  const gName = (id: number) => (id === 9 ? 'Ghost' : undefined)
  const aName = (k: string) => (k === 'tiktok:1' ? 'Ghost Hands' : undefined)
  assert.equal(scopeText({ role: 'admin', scope: { all: false, groups: [], accounts: [] } }, gName, aName), 'Tous les comptes')
  assert.equal(scopeText({ role: 'editor', scope: { all: false, groups: [9], accounts: ['tiktok:1', 'x:2'] } }, gName, aName), 'Ghost, Ghost Hands')
  assert.equal(scopeText({ role: 'viewer', scope: { all: false, groups: [], accounts: [] } }, gName, aName), 'Aucun compte')
  assert.equal(personLine({ pending: true, owner: false, role: 'editor', scope: { all: true, groups: [], accounts: [] } }, 'Tous'), 'Invitation envoyée · Tous')
  assert.equal(shareDoneText({ invited: true }, 'a@b.fr', 'X'), 'Invitation envoyée à a@b.fr : l’accès s’ouvrira à son inscription.')
  assert.equal(shareDoneText({}, 'a@b.fr', 'tout l’espace'), 'a@b.fr a maintenant accès à tout l’espace.')
  assert.equal(isEmail('a@b.fr'), true)
  assert.equal(isEmail('a@b'), false)
})
