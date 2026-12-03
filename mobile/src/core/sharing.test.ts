// FICHIER COPIÉ depuis shared/cm-core/sharing.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { listTools } from './accounts.ts'
import {
  addableToGroup, filterAccounts, filterPeople, fromKey, groupReturn, peopleByGroup, platformsOf, readParams,
  sectionsByGroup, shareableAccounts, toggleAll, views, type AccountLike, type PersonLike,
} from './sharing.ts'

const acc = (platform: AccountLike['platform'], id: number, org_id: number | null = null, name = `${platform}${id}`): AccountLike =>
  ({ platform, id, org_id, name, mine: org_id === null })

test('outils de liste selon le nombre d’éléments (listTools commun)', () => {
  assert.deepEqual(listTools(5), { chips: false, search: false, sections: false })
  assert.deepEqual(listTools(6), { chips: true, search: false, sections: false })
  assert.deepEqual(listTools(15), { chips: true, search: true, sections: false })
  assert.deepEqual(listTools(50), { chips: true, search: true, sections: true })
})

test('comptes partageables : seulement les miens (un compte partagé avec moi reste à son propriétaire)', () => {
  const mine = acc('tiktok', 1), other = acc('youtube', 2, -7), shared = acc('instagram', 3, -9)
  assert.deepEqual(shareableAccounts([mine, other, shared]), [mine])
})

test('ajouter à un groupe : mes comptes pas encore dedans, et seulement pour sa propriétaire', () => {
  const a = acc('tiktok', 1), b = acc('youtube', 2), c = acc('tiktok', 3, -7)
  const g = { id: 1, name: 'A', org_id: null, accounts: [{ platform: 'tiktok' as const, id: 1 }], can_rename: true }
  assert.deepEqual(addableToGroup([a, b, c], g), [b])
  assert.deepEqual(addableToGroup([a, b, c], { ...g, can_rename: false }), [])
  assert.deepEqual(addableToGroup([a, b, c], { ...g, org_id: -7 }), [])     // groupe d'une autre personne
})

test('filtre par plateforme et recherche sans accents', () => {
  const list = [acc('tiktok', 1, null, 'Éléonore'), acc('youtube', 2, null, 'Studio'), acc('tiktok', 3, null, 'Paul')]
  assert.deepEqual(filterAccounts(list, { platform: 'tiktok' }).map(a => a.id), [1, 3])
  assert.deepEqual(filterAccounts(list, { q: 'eleo' }).map(a => a.id), [1])
  assert.deepEqual(filterAccounts(list, { q: '@Studio' }).map(a => a.id), [2])          // @ de tête ignoré
  assert.deepEqual(platformsOf(list), ['tiktok', 'youtube'])
  // Threads et Pages Facebook : après Instagram, dans l'ordre du registre.
  assert.deepEqual(platformsOf([acc('facebook', 4), acc('threads', 5), acc('instagram', 6)]), ['instagram', 'threads', 'facebook'])
  assert.deepEqual(platformsOf([acc('facebook', 5), acc('threads', 4), acc('tiktok', 1)]), ['tiktok', 'threads', 'facebook'])
})

test('sections par groupe, puis « Sans groupe »', () => {
  const list = [acc('tiktok', 1), acc('youtube', 2), acc('tiktok', 3)]
  const groups = [{ id: 5, name: 'Client A', accounts: [{ platform: 'tiktok' as const, id: 1 }, { platform: 'youtube' as const, id: 2 }] },
    { id: 6, name: 'Vide', accounts: [] }]
  const s = sectionsByGroup(list, groups)
  assert.deepEqual(s.map(x => [x.key, x.items.length]), [['g5', 2], ['none', 1]])
  assert.equal(s[0].group?.name, 'Client A')
})

test('clé cochée → compte pour l’API', () => {
  assert.deepEqual(fromKey('threads:12'), { platform: 'threads', account_id: 12 })
})

test('tout cocher / tout décocher', () => {
  assert.deepEqual(toggleAll(['a'], ['a', 'b']), ['a', 'b'])
  assert.deepEqual(toggleAll(['a', 'b', 'c'], ['a', 'b']), ['c'])
  assert.deepEqual(toggleAll([], []), [])
})

const person = (email: string, groups: [number, PersonLike['status']][], status: PersonLike['status'] = 'accepted'): PersonLike => ({
  email, name: null, status, role: 'editor', accounts: 1, can_manage: true,
  groups: groups.map(([group_id, st], i) => ({ share_id: i, group_id, role: 'editor', status: st, accounts: 1 })),
})

test('personnes par groupe (refus exclus) et filtre « En attente »', () => {
  const people = [person('a@x.fr', [[1, 'accepted'], [2, 'pending']]), person('b@x.fr', [[1, 'declined']])]
  assert.deepEqual([...peopleByGroup(people)], [[1, 1], [2, 1]])
  assert.deepEqual(filterPeople(people, { pending: true }).map(p => p.email), ['a@x.fr'])
  assert.deepEqual(filterPeople(people, { q: 'B@' }).map(p => p.email), ['b@x.fr'])
})

test('paramètres de l’adresse (texte ou URLSearchParams)', () => {
  assert.deepEqual(readParams('?groupe=12&personne=Karim@X.fr&vue=avec-moi'), { view: 'avec-moi', group: 12, person: 'karim@x.fr', invitation: null, link: null })
  assert.deepEqual(readParams('?invitation=abc&lien=tok&vue=autre'), { view: null, group: null, person: null, invitation: null, link: 'tok' })
  assert.deepEqual(readParams(new URLSearchParams({ invitation: '4', vue: 'groupes' })), { view: 'groupes', group: null, person: null, invitation: 4, link: null })
})

test('onglets : une vue vide n’a pas d’onglet ; vue demandée si elle existe', () => {
  assert.deepEqual(views({ people: 0, groups: 0, withMe: 0, canCreate: true }, null), { tabs: [], open: null })
  // Seulement « Partagé avec moi », mais des comptes à moi : « Mes groupes » reste là pour en créer un.
  assert.deepEqual(views({ people: 0, groups: 0, withMe: 1, canCreate: true }, null), { tabs: ['groupes', 'avec-moi'], open: 'groupes' })
  assert.deepEqual(views({ people: 0, groups: 0, withMe: 1, canCreate: false }, null), { tabs: ['avec-moi'], open: 'avec-moi' })
  assert.deepEqual(views({ people: 2, groups: 1, withMe: 0, canCreate: true }, 'groupes'), { tabs: ['personnes', 'groupes'], open: 'groupes' })
  assert.deepEqual(views({ people: 0, groups: 0, withMe: 1, canCreate: false }, 'groupes'), { tabs: ['avec-moi'], open: 'avec-moi' })
})

test('retour sur le groupe après une connexion lancée depuis sa fiche', () => {
  const now = 1_700_000_000_000
  assert.equal(groupReturn(`12:${now - 60_000}`, now), 12)
  assert.equal(groupReturn(`12:${now - 31 * 60_000}`, now), null)
  assert.equal(groupReturn(`12:${now + 60_000}`, now), null)
  assert.equal(groupReturn('abc', now), null)
  assert.equal(groupReturn(null, now), null)
})
