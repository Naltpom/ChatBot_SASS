// FICHIER COPIÉ depuis shared/cm-core/accounts.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  applyFilter, bulkTargets, canAddToGroup, drawerChoices, filterChips, groupAddReport, groupChoices, initiallyOpen, isDisconnected, listTools, matches,
  newGroupOrg, parseAccountKey, problemOf, profileUrl, sectionsOf, sectionState, sortAccounts, splitForGroup, stateOf, toggleKey,
  toggleSection, type AccountLike,
} from './accounts.ts'

// Cas réunis des tests du site (cm/src/pages/accounts-logic.test.ts) et de l'app
// (mobile/src/features/accounts/logic.test.ts) : chaque projet n'y garde que ses fonctions propres.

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

type Acc = AccountLike & { role?: string; mine?: boolean }
const ac = (platform: Acc['platform'], id: number, name: string, extra: Partial<Acc> = {}): Acc =>
  ({ platform, id, name, needs_reconnect: false, mode: 'api', stats: null, ...extra })

test('ce qui demande une action passe en tête, puis plateforme, puis nom', () => {
  const list = [
    ac('instagram', 1, 'zeta'), ac('tiktok', 2, '@Élodie'), ac('youtube', 3, 'Alpha', { missing_scopes: ['x'] }),
    ac('tiktok', 4, 'beta'), ac('instagram', 5, 'Omega', { needs_reconnect: true }), ac('youtube', 6, 'gamma', { stats: { error: 'x' } }),
  ]
  assert.deepEqual(sortAccounts(list).map(a => a.id), [5, 3, 6, 4, 2, 1])
  assert.deepEqual(sortAccounts(list.slice(0, 5)).map(a => a.id), [5, 3, 4, 2, 1])
  assert.equal(problemOf(list[4]), 'reconnect')
  assert.equal(problemOf(list[2]), 'permissions')
  assert.equal(problemOf(list[5]), null)
  assert.equal(problemOf(list[0]), null)
})

test('état affiché : priorités (expiré avant routine, relevé en échec, connecté)', () => {
  assert.equal(stateOf(ac('tiktok', 1, 'a', { needs_reconnect: true, mode: 'routine' })).label, 'Expiré · à reconnecter')
  assert.equal(stateOf(ac('tiktok', 1, 'a', { mode: 'routine' })).tone, 'muted')
  assert.equal(stateOf(ac('instagram', 1, 'a', { missing_scopes: ['x'] })).label, 'Droits à mettre à jour')
  assert.equal(stateOf(ac('tiktok', 1, 'a', { stats: { error: 'x' } })).label, 'Relevé en échec')
  assert.equal(stateOf(ac('tiktok', 1, 'a')).tone, 'ok')
  // Déconnecté (gardé jusqu'à « Supprimer les données ») : jamais « à traiter », en fin de liste.
  const gone = ac('tiktok', 7, 'aaa', { needs_reconnect: true, status: 'disconnected' })
  assert.equal(stateOf(gone).label, 'Déconnecté')
  assert.equal(problemOf(gone), null)
  assert.deepEqual(sortAccounts([gone, ac('instagram', 9, 'zzz')]).map(a => a.id), [9, 7])
})

test('outils de liste selon le nombre de comptes', () => {
  assert.deepEqual(listTools(5), { chips: false, search: false, sections: false })
  assert.deepEqual(listTools(6), { chips: true, search: false, sections: false })
  assert.deepEqual(listTools(15), { chips: true, search: true, sections: false })
  assert.deepEqual(listTools(50), { chips: true, search: true, sections: true })
  assert.deepEqual(listTools(500), { chips: true, search: true, sections: true })
})

test('pastilles : À traiter seulement s’il y en a, plateformes seulement s’il y en a au moins deux', () => {
  const tiktoks = [ac('tiktok', 1, 'a'), ac('tiktok', 2, 'b')]
  assert.deepEqual(filterChips(tiktoks).map(c => c.value), ['all'])
  const mixed = [...tiktoks, ac('instagram', 3, 'c', { needs_reconnect: true })]
  assert.deepEqual(filterChips(mixed), [
    { value: 'all', count: 3, alert: false }, { value: 'todo', count: 1, alert: true },
    { value: 'tiktok', count: 2, alert: false }, { value: 'instagram', count: 1, alert: true },
  ])
  assert.deepEqual(applyFilter(mixed, 'todo', '').map(a => a.id), [3])
  assert.deepEqual(applyFilter(mixed, 'tiktok', 'B').map(a => a.id), [2])
})

test('recherche sans accents ni @, sur le nom, le pseudo et le handle', () => {
  assert.ok(matches(ac('tiktok', 1, '@Élodie.Piano'), 'elodie'))
  assert.ok(matches(ac('tiktok', 1, 'Élodie.Piano'), '@elodie'))
  assert.ok(matches(ac('instagram', 2, '', { name: null, username: 'piano.fr' }), '@piano'))
  assert.ok(matches(ac('youtube', 3, 'Chaîne', { handle: '@studio' }), 'studio'))
  assert.ok(!matches(ac('youtube', 4, 'x'), 'y'))
  assert.ok(matches(ac('youtube', 4, 'x'), '  '))
})

test('sections par groupe (compte dans deux groupes : dans les deux), puis sans groupe ; sinon par plateforme', () => {
  const list = sortAccounts([ac('tiktok', 1, 'a'), ac('youtube', 2, 'b'), ac('instagram', 3, 'c'), ac('tiktok', 4, 'd', { needs_reconnect: true }),
    ac('facebook', 5, 'e'), ac('threads', 6, 'f')])
  const groups = [
    { id: 7, name: 'Zoé', color: null, accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'tiktok' as const, id: 4 }] },
    { id: 8, name: 'Client A', color: 'blue' as const, accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'youtube' as const, id: 99 }] },
    { id: 9, name: 'Vide', color: null, accounts: [] },
  ]
  const s = sectionsOf(list, groups)
  assert.deepEqual(s.map(x => [x.key, x.accounts.map(a => a.id)]), [['g8', [1]], ['g7', [4, 1]], ['none', [2, 3, 6, 5]]])
  const byPlatform = sectionsOf(list, [])
  assert.deepEqual(byPlatform.map(x => [x.key, x.accounts.map(a => a.id)]), [['tiktok', [4, 1]], ['youtube', [2]], ['instagram', [3]], ['threads', [6]], ['facebook', [5]]])
  // Threads et Pages Facebook : après Instagram, dans cet ordre.
  const meta = sortAccounts([ac('facebook', 9, 'a'), ac('threads', 8, 'b'), ac('instagram', 7, 'c')])
  assert.deepEqual(sectionsOf(meta, []).map(x => x.key), ['instagram', 'threads', 'facebook'])
  assert.deepEqual([...initiallyOpen(s)].sort(), ['g7', 'g8', 'none'])
  const many = [...s, { key: 'x', kind: 'none' as const, accounts: [ac('tiktok', 5, 'e')] }]
  assert.deepEqual([...initiallyOpen(many)], ['g7'])
})

test('adresse de la fiche compte', () => {
  assert.deepEqual(parseAccountKey('youtube:12'), { platform: 'youtube', id: 12 })
  assert.equal(parseAccountKey('youtube:'), null)
  assert.equal(parseAccountKey('youtube:x'), null)
  assert.deepEqual(parseAccountKey('facebook:1'), { platform: 'facebook', id: 1 })
  assert.deepEqual(parseAccountKey('facebook:7'), { platform: 'facebook', id: 7 })
  assert.deepEqual(parseAccountKey('threads:7'), { platform: 'threads', id: 7 })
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
  assert.equal(profileUrl({ platform: 'threads', username: null }), null)
  assert.equal(profileUrl({ platform: 'facebook', username: 'boulangerie.kiwi', page_id: '123' }), 'https://www.facebook.com/boulangerie.kiwi')
  assert.equal(profileUrl({ platform: 'facebook', username: 'monstudio' }), 'https://www.facebook.com/monstudio')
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
  const list = [ac('tiktok', 1, 'A'), ac('tiktok', 2, 'B', { role: 'viewer', mine: false }), ac('youtube', 3, 'C', { needs_reconnect: true })]
  const b = bulkTargets(new Set(['tiktok:1', 'tiktok:2', 'youtube:3']), list)
  assert.deepEqual(b.refresh.map(a => a.id), [1])
  assert.deepEqual(b.notify.map(a => a.id), [1, 2, 3])
  assert.deepEqual(b.share.map(a => a.id), [1, 3])
  // Comptes réduits à leur clé (l'app passe parfois des objets partiels).
  const bare = bulkTargets(new Set(['tiktok:1', 'tiktok:2']), [{ platform: 'tiktok' as const, id: 1 }, { platform: 'tiktok' as const, id: 2, role: 'viewer', mine: false }])
  assert.deepEqual(bare.refresh.map(a => a.id), [1])
  assert.deepEqual(bare.share.map(a => a.id), [1])
})

test('ajouter à un groupe en lot : groupes proposés, propriétaire du nouveau groupe, comptes d’un autre propriétaire, bilan', () => {
  assert.deepEqual(groupChoices([{ id: 1, can_share: true }, { id: 2, can_share: false }, { id: 3 }]).map(g => g.id), [1])
  const spaces = [{ org_id: null, cm_role: 'admin' }, { org_id: 7, cm_role: 'admin' }, { org_id: 9, cm_role: 'editor' }]
  const picked = [{ org_id: 9 }, { org_id: 9 }, { org_id: 9 }, { org_id: 7 }, { org_id: 7 }, { org_id: null }]
  assert.equal(newGroupOrg(picked, spaces), 7)                  // 9 a plus de comptes, mais je ne l'administre pas
  assert.equal(newGroupOrg([{ org_id: 9 }], spaces), undefined)
  assert.equal(newGroupOrg([{}], []), null)                      // espace perso (sans ligne) : à moi
  assert.equal(canAddToGroup([], [{ can_share: true }], spaces), false)               // aucun compte choisi
  assert.equal(canAddToGroup([{ org_id: 9 }], [{ can_share: true }], spaces), true)   // un groupe où ajouter
  assert.equal(canAddToGroup([{ org_id: 9 }], [{ can_share: false }], spaces), false) // ni groupe, ni tiroir administré
  assert.equal(canAddToGroup([{ org_id: 7 }], [], spaces), true)                       // nouveau groupe dans le tiroir 7
  const s = splitForGroup(picked, 9)
  assert.equal(s.send.length, 3); assert.equal(s.otherOwner.length, 3)
  assert.equal(splitForGroup(picked, null).send.length, 1)
  assert.deepEqual(groupAddReport({ added: 2, already: 1, not_yours: 1, not_found: 1, full: 0 }, 2),
    { added: 2, already: 1, notYours: 1, elsewhere: 3, full: 0, complete: false })
  assert.equal(groupAddReport({ added: 2, already: 1 }, 0).complete, true)
  assert.equal(groupAddReport({ added: 2 }, 0).complete, true)
  const b = bulkTargets(new Set(['tiktok:1', 'youtube:3']), [ac('tiktok', 1, 'A'), ac('youtube', 3, 'C', { needs_reconnect: true })])
  assert.deepEqual(b.group.map(a => a.id), [1, 3])
  assert.deepEqual(b.reconnect.map(a => a.id), [3])
  const m = bulkTargets(new Set(['tiktok:1', 'youtube:3']), [{ platform: 'tiktok' as const, id: 1 }, { platform: 'youtube' as const, id: 3, missing_scopes: ['x'] }])
  assert.deepEqual(m.group.map(a => a.id), [1, 3])
  assert.deepEqual(m.reconnect.map(a => a.id), [3])
})
