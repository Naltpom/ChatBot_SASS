import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account, Group } from '../../../lib/api'
import {
  applyFilter, canReconnectAccount, claimToken, connectEnabled, filterAccounts, filterChips, groupsOf, initiallyOpen, isEmail, listTools, matches,
  parseAccountKey, problemOf, sectionsOf, sortAccounts, stateOf,
  profileUrl, accountKind, offeredPlatforms, connectChoices,
  bulkTargets, sectionState, toggleKey, toggleSection, groupAddReport, groupChoices, newGroupOrg, splitForGroup,
} from './logic.ts'

const acc = (platform: Account['platform'], id: number, name: string, followers = 0, extra: Partial<Account> = {}): Account => ({
  platform, id, name, avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null, mode: 'api',
  stats: { followers, views: null, likes: null, videos: null, updated_at: null, error: null }, ...extra,
})
const accounts = [acc('tiktok', 1, 'Ghost Hands', 100), acc('youtube', 2, 'Élodie', 50), acc('instagram', 3, 'piano.fr', 0, { username: 'piano.fr' })]
const group: Group = { id: 9, name: 'Ghost', color: 'blue', accounts: [{ platform: 'tiktok', id: 1 }, { platform: 'youtube', id: 2 }, { platform: 'tiktok', id: 99 }] }

test('account state priority', () => {
  assert.equal(stateOf({ ...acc('tiktok', 1, 'a'), needs_reconnect: true, mode: 'routine' }).label, 'Expiré · à reconnecter')
  assert.equal(stateOf({ ...acc('tiktok', 1, 'a'), mode: 'routine' }).tone, 'muted')
  assert.equal(stateOf(acc('instagram', 1, 'a', 0, { missing_scopes: ['x'] })).label, 'Droits à mettre à jour')
  assert.equal(stateOf(acc('tiktok', 1, 'a', 0, { stats: { error: 'x' } as Account['stats'] })).label, 'Relevé en échec')
  assert.equal(stateOf(acc('tiktok', 1, 'a')).tone, 'ok')
  // Déconnecté (gardé jusqu'à « Supprimer les données ») : jamais « à traiter », en fin de liste.
  const gone = { ...acc('tiktok', 2, 'a'), needs_reconnect: true, status: 'disconnected' as const }
  assert.equal(stateOf(gone).label, 'Déconnecté')
  assert.equal(problemOf(gone), null)
  assert.deepEqual(sortAccounts([gone, acc('youtube', 3, 'z')]).map(a => a.id), [3, 2])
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
  // Threads et Pages Facebook : après Instagram, dans cet ordre.
  const meta = sortAccounts([acc('facebook', 9, 'a'), acc('threads', 8, 'b'), acc('instagram', 7, 'c')])
  assert.deepEqual(sectionsOf(meta, []).map(x => x.key), ['instagram', 'threads', 'facebook'])
  assert.equal(initiallyOpen(s).size, 3)
  assert.deepEqual(parseAccountKey('youtube:12'), { platform: 'youtube', id: 12 })
  assert.deepEqual(parseAccountKey('threads:12'), { platform: 'threads', id: 12 })
  assert.deepEqual(parseAccountKey('facebook:7'), { platform: 'facebook', id: 7 })
  assert.equal(parseAccountKey('youtube:x'), null)
})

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

test('podcast : proposé par formulaire dans Mes réseaux, jamais par une page d’autorisation', () => {
  const cfg = { tiktok: true, youtube: true, instagram_api: true, threads: true, facebook: true, podcast: true }
  assert.deepEqual(offeredPlatforms(cfg), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  const choices = connectChoices(cfg)
  assert.deepEqual(choices.map(c => c.platform), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast'])
  assert.deepEqual(choices.filter(c => c.mode === 'form').map(c => c.platform), ['podcast'])
  assert.equal(choices.find(c => c.platform === 'podcast')?.enabled, true)
  // Serveur sans la plateforme podcast : pas proposée, comme sur le site.
  assert.equal(connectChoices({ ...cfg, podcast: false }).find(c => c.platform === 'podcast'), undefined)
  assert.equal(connectChoices(null).find(c => c.platform === 'podcast'), undefined)
})

test('connexion : un réseau fermé à la personne n’est jamais proposé', () => {
  const cfg = { tiktok: true, youtube: true, instagram_api: true, threads: true, facebook: true, podcast: true,
    features: { platform_access: { youtube: false, podcast: false } } }
  assert.deepEqual(offeredPlatforms(cfg), ['tiktok', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(connectChoices(cfg).map(c => c.platform), ['tiktok', 'instagram', 'threads', 'facebook'])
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

test('isEmail', () => {
  assert.equal(isEmail('a@b.fr'), true)
  assert.equal(isEmail('a@b'), false)
})

test('lien « Voir sur … » : profil public de la plateforme, rien sans identifiant', () => {
  assert.equal(profileUrl({ platform: 'tiktok', username: 'studio.demo' }), 'https://www.tiktok.com/@studio.demo')
  assert.equal(profileUrl({ platform: 'instagram', username: 'kiwi' }), 'https://www.instagram.com/kiwi/')
  assert.equal(profileUrl({ platform: 'youtube', handle: 'Chaine' }), 'https://www.youtube.com/@Chaine')
  assert.equal(profileUrl({ platform: 'youtube', handle: null }), null)
  assert.equal(profileUrl({ platform: 'threads', username: 'kiwi' }), 'https://www.threads.com/@kiwi')
  assert.equal(profileUrl({ platform: 'facebook', username: 'monstudio' }), 'https://www.facebook.com/monstudio')
  assert.equal(profileUrl({ platform: 'facebook', username: null, page_id: '1234' }), 'https://www.facebook.com/1234')
  assert.equal(profileUrl({ platform: 'threads', username: null }), null)
})

test('sélection en lot : un compte, tout le groupe, cibles de chaque action', () => {
  let sel = toggleKey(new Set(), 'tiktok:1')
  assert.equal(sectionState(sel, ['tiktok:1', 'tiktok:2']), 'some')
  sel = toggleSection(sel, ['tiktok:1', 'tiktok:2'])
  assert.equal(sectionState(sel, ['tiktok:1', 'tiktok:2']), 'all')
  assert.equal(sectionState(toggleSection(sel, ['tiktok:1', 'tiktok:2']), ['tiktok:1']), 'none')
  const list = [
    { platform: 'tiktok' as const, id: 1 },
    { platform: 'tiktok' as const, id: 2, role: 'viewer', mine: false },
    { platform: 'youtube' as const, id: 3, needs_reconnect: true },
  ]
  const b = bulkTargets(new Set(['tiktok:1', 'tiktok:2', 'youtube:3']), list)
  assert.deepEqual(b.refresh.map(a => a.id), [1])
  assert.deepEqual(b.notify.map(a => a.id), [1, 2, 3])
  assert.deepEqual(b.share.map(a => a.id), [1, 3])
})

test('ajouter à un groupe en lot : groupes proposés, propriétaire du nouveau groupe, comptes d’un autre propriétaire, bilan', () => {
  assert.deepEqual(groupChoices([{ id: 1, can_share: true }, { id: 2, can_share: false }, { id: 3 }]).map(g => g.id), [1])
  const spaces = [{ org_id: null, cm_role: 'admin' }, { org_id: 7, cm_role: 'admin' }, { org_id: 9, cm_role: 'editor' }]
  const picked = [{ org_id: 9 }, { org_id: 9 }, { org_id: 9 }, { org_id: 7 }, { org_id: 7 }, { org_id: null }]
  assert.equal(newGroupOrg(picked, spaces), 7)
  assert.equal(newGroupOrg([{ org_id: 9 }], spaces), undefined)
  assert.equal(newGroupOrg([{}], []), null)
  const s = splitForGroup(picked, 9)
  assert.equal(s.send.length, 3); assert.equal(s.otherOwner.length, 3)
  assert.deepEqual(groupAddReport({ added: 2, already: 1, not_yours: 1, not_found: 1, full: 0 }, 2),
    { added: 2, already: 1, notYours: 1, elsewhere: 3, full: 0, complete: false })
  assert.equal(groupAddReport({ added: 2 }, 0).complete, true)
  const b = bulkTargets(new Set(['tiktok:1', 'youtube:3']), [{ platform: 'tiktok' as const, id: 1 }, { platform: 'youtube' as const, id: 3, missing_scopes: ['x'] }])
  assert.deepEqual(b.group.map(a => a.id), [1, 3])
  assert.deepEqual(b.reconnect.map(a => a.id), [3])
})

test('reconnecter : une émission par son propriétaire seulement, un réseau par l’administrateur de son espace', () => {
  // Administrateur du tiroir d'un autre : réseau oui (le serveur le dit), émission non.
  assert.equal(canReconnectAccount({ platform: 'tiktok', role: 'admin', mine: false, can_manage: false, can_reconnect: true }), true)
  assert.equal(canReconnectAccount({ platform: 'podcast', role: 'admin', mine: false, can_manage: false, can_reconnect: true }), false)
  assert.equal(canReconnectAccount({ platform: 'podcast', role: 'admin', can_manage: true, can_reconnect: true }), true)
  // Serveur sans ces champs : « admin et à moi » pour l'émission, admin suffit pour un réseau.
  assert.equal(canReconnectAccount({ platform: 'podcast', role: 'admin', mine: false }), false)
  assert.equal(canReconnectAccount({ platform: 'instagram', role: 'admin', mine: false }), true)
  assert.equal(canReconnectAccount({ platform: 'podcast' }), true)
  assert.equal(canReconnectAccount({ platform: 'podcast', role: 'editor' }), false)
})

test('connexion : une plateforme optionnelle (LinkedIn, Threads, Facebook, podcast) n’est proposée que si /config l’ouvre', () => {
  const cfg = { tiktok: false, youtube: true, instagram_api: true, threads: false, facebook: false, podcast: false }
  const without = connectChoices(cfg)
  assert.deepEqual(without.map(c => c.platform), ['tiktok', 'youtube', 'instagram'])
  assert.equal(without.find(c => c.platform === 'tiktok')?.enabled, false)
  const withLinkedIn = connectChoices({ ...cfg, linkedin: true })
  assert.deepEqual(withLinkedIn.map(c => c.platform), ['tiktok', 'youtube', 'instagram', 'linkedin'])
  assert.deepEqual(withLinkedIn.find(c => c.platform === 'linkedin'), { platform: 'linkedin', mode: 'oauth', enabled: true })
  assert.deepEqual(connectChoices({ ...cfg, linkedin: true, features: { platform_access: { linkedin: false } } }).map(c => c.platform), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(connectChoices(null).map(c => c.platform), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(offeredPlatforms({ ...cfg, linkedin: true }), ['tiktok', 'youtube', 'instagram', 'linkedin'])
})
