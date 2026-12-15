import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account } from '../../../lib/api'
import {
  addChoices, applyFilter, bulkTargets, canReconnectAccount, chipPlatforms, connectChoices, connectEnabled, connectsByForm, filterChips, groupAddReport, groupChoices, newGroupOrg, splitForGroup, initiallyOpen, listTools, matches, parseAccountKey, problemOf, profileUrl, sectionsOf, sectionState,
  sortAccounts, stateOf, toggleKey, toggleSection,
} from './accounts-logic.ts'

const acc = (platform: Account['platform'], id: number, name: string, extra: Partial<Account> = {}): Account => ({
  platform, id, name, avatar_url: null, needs_reconnect: false, can_publish: true, stats_available: true, connected_at: null, mode: 'api',
  stats: null, ...extra,
})

test('ce qui demande une action passe en tête, puis plateforme, puis nom', () => {
  const list = [
    acc('instagram', 1, 'zeta'), acc('tiktok', 2, '@Élodie'), acc('youtube', 3, 'Alpha', { missing_scopes: ['x'] }),
    acc('tiktok', 4, 'beta'), acc('instagram', 5, 'Omega', { needs_reconnect: true }), acc('youtube', 6, 'gamma', { stats: { error: 'x' } as Account['stats'] }),
  ]
  assert.deepEqual(sortAccounts(list).map(a => a.id), [5, 3, 6, 4, 2, 1])
  assert.equal(problemOf(list[4]), 'reconnect')
  assert.equal(problemOf(list[2]), 'permissions')
  assert.equal(problemOf(list[5]), null)
  assert.equal(stateOf(list[2]).label, 'Droits à mettre à jour')
  assert.equal(stateOf(acc('instagram', 9, 'r', { mode: 'routine' })).tone, 'muted')
})

test('compte déconnecté : statut à part, jamais « à traiter », en fin de liste', () => {
  const gone = acc('tiktok', 7, 'aaa', { needs_reconnect: true, status: 'disconnected' })
  assert.equal(stateOf(gone).label, 'Déconnecté')
  assert.equal(stateOf(acc('tiktok', 8, 'b', { needs_reconnect: true })).label, 'Expiré · à reconnecter')
  assert.equal(problemOf(gone), null)
  assert.deepEqual(sortAccounts([gone, acc('instagram', 9, 'zzz')]).map(a => a.id), [9, 7])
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

test('connexion : un réseau fermé à la personne n’est jamais proposé', () => {
  const base = { tiktok: true, youtube: true, instagram_api: true, threads: true, facebook: true, podcast: true }
  const closed = { ...base, features: { platform_access: { youtube: false, threads: false, podcast: false } } }
  assert.deepEqual(addChoices(closed), ['tiktok', 'instagram', 'facebook'])
  assert.deepEqual(connectChoices(closed), ['tiktok', 'instagram', 'facebook'])
  assert.deepEqual(addChoices({ ...base, features: { platform_tiktok: false } }), ['youtube', 'instagram', 'threads', 'facebook', 'podcast'])
})

test('podcast : proposé par formulaire dans Mes réseaux quand /config l’ouvre, jamais dans les listes OAuth', () => {
  const base = { tiktok: true, youtube: true, instagram_api: true, threads: true, facebook: true }
  assert.deepEqual(addChoices({ ...base, podcast: true }), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast'])
  assert.deepEqual(addChoices({ ...base, podcast: false }), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(addChoices(base), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(connectChoices({ ...base, podcast: true }), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.equal(connectsByForm('podcast'), true)
  assert.deepEqual((['tiktok', 'youtube', 'instagram', 'threads', 'facebook'] as const).filter(connectsByForm), [])
})

test('pastilles de plateforme : Threads et Facebook seulement avec un compte', () => {
  assert.deepEqual(chipPlatforms([]), ['tiktok', 'youtube', 'instagram'])
  assert.deepEqual(chipPlatforms([acc('facebook', 1, 'p')]), ['tiktok', 'youtube', 'instagram', 'facebook'])
  assert.deepEqual(chipPlatforms([acc('podcast', 2, 'Émission')]), ['tiktok', 'youtube', 'instagram', 'podcast'])
})

test('outils de liste selon le nombre de comptes', () => {
  assert.deepEqual(listTools(5), { chips: false, search: false, sections: false })
  assert.deepEqual(listTools(6), { chips: true, search: false, sections: false })
  assert.deepEqual(listTools(15), { chips: true, search: true, sections: false })
  assert.deepEqual(listTools(500), { chips: true, search: true, sections: true })
})

test('pastilles : À traiter seulement s’il y en a, plateformes seulement s’il y en a au moins deux', () => {
  const tiktoks = [acc('tiktok', 1, 'a'), acc('tiktok', 2, 'b')]
  assert.deepEqual(filterChips(tiktoks).map(c => c.value), ['all'])
  const mixed = [...tiktoks, acc('instagram', 3, 'c', { needs_reconnect: true })]
  assert.deepEqual(filterChips(mixed), [
    { value: 'all', count: 3, alert: false }, { value: 'todo', count: 1, alert: true },
    { value: 'tiktok', count: 2, alert: false }, { value: 'instagram', count: 1, alert: true },
  ])
  assert.deepEqual(applyFilter(mixed, 'todo', '').map(a => a.id), [3])
  assert.deepEqual(applyFilter(mixed, 'tiktok', 'B').map(a => a.id), [2])
})

test('recherche sans accents ni @, sur le nom, le pseudo et le handle', () => {
  assert.ok(matches(acc('tiktok', 1, '@Élodie.Piano'), 'elodie'))
  assert.ok(matches(acc('instagram', 2, null as unknown as string, { username: 'piano.fr' }), '@piano'))
  assert.ok(matches(acc('youtube', 3, 'Chaîne', { handle: '@studio' }), 'studio'))
  assert.ok(!matches(acc('youtube', 4, 'x'), 'y'))
  assert.ok(matches(acc('youtube', 4, 'x'), '  '))
})

test('sections par groupe (compte dans deux groupes : dans les deux), puis sans groupe ; sinon par plateforme', () => {
  const list = sortAccounts([acc('tiktok', 1, 'a'), acc('youtube', 2, 'b'), acc('instagram', 3, 'c'), acc('tiktok', 4, 'd', { needs_reconnect: true }),
    acc('facebook', 5, 'e'), acc('threads', 6, 'f')])
  const groups = [
    { id: 7, name: 'Zoé', color: null, accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'tiktok' as const, id: 4 }] },
    { id: 8, name: 'Client A', color: 'blue' as const, accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'youtube' as const, id: 99 }] },
    { id: 9, name: 'Vide', color: null, accounts: [] },
  ]
  const s = sectionsOf(list, groups)
  assert.deepEqual(s.map(x => [x.key, x.accounts.map(a => a.id)]), [['g8', [1]], ['g7', [4, 1]], ['none', [2, 3, 6, 5]]])
  const byPlatform = sectionsOf(list, [])
  assert.deepEqual(byPlatform.map(x => [x.key, x.accounts.map(a => a.id)]), [['tiktok', [4, 1]], ['youtube', [2]], ['instagram', [3]], ['threads', [6]], ['facebook', [5]]])
  assert.deepEqual([...initiallyOpen(s)].sort(), ['g7', 'g8', 'none'])
  const many = [...s, { key: 'x', kind: 'none' as const, accounts: [acc('tiktok', 5, 'e')] }]
  assert.deepEqual([...initiallyOpen(many)], ['g7'])
})

test('adresse de la fiche compte', () => {
  assert.deepEqual(parseAccountKey('youtube:12'), { platform: 'youtube', id: 12 })
  assert.equal(parseAccountKey('youtube:'), null)
  assert.deepEqual(parseAccountKey('facebook:1'), { platform: 'facebook', id: 1 })
  assert.deepEqual(parseAccountKey('threads:7'), { platform: 'threads', id: 7 })
  assert.deepEqual(parseAccountKey('podcast:3'), { platform: 'podcast', id: 3 })
  assert.equal(parseAccountKey('twitter:1'), null)
  assert.equal(parseAccountKey(null), null)
})

test('lien « Voir sur … » : profil public de la plateforme, rien sans identifiant', () => {
  assert.equal(profileUrl({ platform: 'tiktok', username: 'studio.demo' }), 'https://www.tiktok.com/@studio.demo')
  assert.equal(profileUrl({ platform: 'instagram', username: 'kiwi' }), 'https://www.instagram.com/kiwi/')
  assert.equal(profileUrl({ platform: 'youtube', handle: '@Chaine' }), 'https://www.youtube.com/@Chaine')
  assert.equal(profileUrl({ platform: 'youtube', handle: 'Chaine' }), 'https://www.youtube.com/@Chaine')
  assert.equal(profileUrl({ platform: 'youtube', handle: null }), null)
  assert.equal(profileUrl({ platform: 'tiktok' }), null)
  assert.equal(profileUrl({ platform: 'threads', username: 'kiwi' }), 'https://www.threads.com/@kiwi')
  assert.equal(profileUrl({ platform: 'facebook', username: 'boulangerie.kiwi', page_id: '123' }), 'https://www.facebook.com/boulangerie.kiwi')
  assert.equal(profileUrl({ platform: 'facebook', username: null, page_id: '123' }), 'https://www.facebook.com/123')
  assert.equal(profileUrl({ platform: 'facebook' }), null)
})

test('sélection en lot : un compte, tout le groupe, état de la section, cibles de chaque action', () => {
  let sel = toggleKey(new Set(), 'tiktok:1')
  assert.deepEqual([...sel], ['tiktok:1'])
  assert.equal(sectionState(sel, ['tiktok:1', 'tiktok:2']), 'some')
  sel = toggleSection(sel, ['tiktok:1', 'tiktok:2'])
  assert.equal(sectionState(sel, ['tiktok:1', 'tiktok:2']), 'all')
  sel = toggleSection(sel, ['tiktok:1', 'tiktok:2'])
  assert.equal(sectionState(sel, ['tiktok:1', 'tiktok:2']), 'none')
  const list = [acc('tiktok', 1, 'A'), acc('tiktok', 2, 'B', { role: 'viewer', mine: false }), acc('youtube', 3, 'C', { needs_reconnect: true })]
  const b = bulkTargets(new Set(['tiktok:1', 'tiktok:2', 'youtube:3']), list)
  assert.deepEqual(b.refresh.map(a => a.id), [1])
  assert.deepEqual(b.notify.map(a => a.id), [1, 2, 3])
  assert.deepEqual(b.share.map(a => a.id), [1, 3])
})

test('ajouter à un groupe en lot : groupes proposés, propriétaire du nouveau groupe, comptes d’un autre propriétaire, bilan', () => {
  assert.deepEqual(groupChoices([{ id: 1, can_share: true }, { id: 2, can_share: false }, { id: 3 }]).map(g => g.id), [1])
  const spaces = [{ org_id: null, cm_role: 'admin' }, { org_id: 7, cm_role: 'admin' }, { org_id: 9, cm_role: 'editor' }]
  const picked = [{ org_id: 9 }, { org_id: 9 }, { org_id: 9 }, { org_id: 7 }, { org_id: 7 }, { org_id: null }]
  assert.equal(newGroupOrg(picked, spaces), 7)                  // 9 a plus de comptes, mais je ne l'administre pas
  assert.equal(newGroupOrg([{ org_id: 9 }], spaces), undefined)
  assert.equal(newGroupOrg([{}], []), null)                      // espace perso (sans ligne) : à moi
  const s = splitForGroup(picked, 9)
  assert.equal(s.send.length, 3); assert.equal(s.otherOwner.length, 3)
  assert.equal(splitForGroup(picked, null).send.length, 1)
  assert.deepEqual(groupAddReport({ added: 2, already: 1, not_yours: 1, not_found: 1, full: 0 }, 2),
    { added: 2, already: 1, notYours: 1, elsewhere: 3, full: 0, complete: false })
  assert.equal(groupAddReport({ added: 2, already: 1 }, 0).complete, true)
  const b = bulkTargets(new Set(['tiktok:1', 'youtube:3']), [acc('tiktok', 1, 'A'), acc('youtube', 3, 'C', { needs_reconnect: true })])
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
