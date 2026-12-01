// FICHIER COPIÉ depuis shared/cm-core/groups.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  addableAccounts, avatarProblem, canLeaveAll, defaultGroupName, groupPhotos, hasOwnGroupPhoto, isUploadedGroupPhoto, drawerOf, firstPicked, followName, groupInitials, groupPatch, groupPhoto,
  myAccounts, shareableGroups, sharedGroupDescription, type AccountPhotoLike,
} from './groups.ts'
import { newGroupOrg, sectionsOf, splitForGroup } from './accounts.ts'

const acc = (platform: AccountPhotoLike['platform'], id: number, extra: Partial<AccountPhotoLike> = {}): AccountPhotoLike =>
  ({ platform, id, name: `${platform} ${id}`, avatar_url: null, org_id: null, mine: true, ...extra })

const kiwi = acc('instagram', 1, { name: '@kiwi.signal', avatar_url: 'https://cdn/kiwi.jpg' })
const neuron = acc('tiktok', 2, { name: 'Easy Neuron', avatar_url: 'https://cdn/neuron.jpg' })
const bare = acc('threads', 3, { name: null, username: 'ghosthands.music' })
const shared = acc('instagram', 9, { name: 'Review', org_id: -16, mine: false, avatar_url: 'https://cdn/review.jpg' })

test('photo d\'un groupe : la sienne, sinon celle de son premier compte qui en a une', () => {
  const all = [kiwi, neuron, bare, shared]
  assert.equal(groupPhoto({ avatar_url: '/api/cm/groups/4/avatar?v=ab12', accounts: [kiwi] }, all), '/api/cm/groups/4/avatar?v=ab12')
  assert.equal(groupPhoto({ avatar_url: null, accounts: [bare, neuron, kiwi] }, all), 'https://cdn/neuron.jpg')
  assert.equal(groupPhoto({ avatar_url: null, accounts: [bare] }, all), null)
  assert.equal(groupPhoto(null, all), null)
  assert.equal(groupInitials('Kiwi Signal'), 'KS')
  assert.equal(groupInitials('@contes'), 'C')
  assert.equal(groupInitials(''), '?')
})

test('titre proposé : le nom du premier compte coché, gardé une fois changé', () => {
  assert.equal(defaultGroupName(kiwi), 'kiwi.signal')
  assert.equal(defaultGroupName(bare), 'ghosthands.music')
  assert.equal(firstPicked([kiwi, neuron], ['tiktok:2', 'instagram:1']), neuron)
  let s = followName('', '', kiwi)
  assert.deepEqual(s, { name: 'kiwi.signal', proposed: 'kiwi.signal' })
  s = followName(s.name, s.proposed, neuron)                 // pas touché : suit le nouveau premier compte
  assert.equal(s.name, 'Easy Neuron')
  assert.equal(followName('Client A', s.proposed, kiwi).name, 'Client A')   // écrit par la personne : gardé
  assert.equal(followName('', 'Easy Neuron', null).name, '')
})

test('photo envoyée : PNG, JPEG ou WebP de 2 Mo au plus', () => {
  assert.equal(avatarProblem({ size: 1000, type: 'image/png' }), null)
  assert.equal(avatarProblem({ size: 1000, type: '', name: 'photo.JPG' }), null)
  assert.equal(avatarProblem({ size: 1000, type: 'image/gif' }), 'type')
  assert.equal(avatarProblem({ size: 3 * 1024 * 1024, type: 'image/webp' }), 'size')
})

test('modification d\'un groupe : seulement ce qui change', () => {
  const g = { name: 'Kiwi', description: 'Fictions', color: 'blue' as const }
  assert.deepEqual(groupPatch(g, { name: 'Kiwi', description: 'Fictions', photo: 'keep' }), {})
  assert.deepEqual(groupPatch(g, { name: ' Kiwi 2 ', description: '', photo: 'reset' }), { name: 'Kiwi 2', description: '', avatar_url: null })
  assert.equal(groupPatch(g, { name: 'Kiwi', description: 'x'.repeat(600), photo: 'keep' }).description?.length, 500)
})

test('qui va dans quel groupe : mes comptes seulement, un tiroir par groupe (identifiants négatifs compris)', () => {
  const all = [kiwi, neuron, shared]
  assert.deepEqual(myAccounts(all), [kiwi, neuron])
  assert.equal(drawerOf(all, ['instagram:1']), null)
  assert.deepEqual(addableAccounts(all, { accounts: [kiwi], org_id: null, can_rename: true }), [neuron])
  assert.deepEqual(addableAccounts(all, { accounts: [], org_id: -16, can_rename: false }), [])
  const groups = [{ id: 5, name: 'Review', org_id: -16, accounts: [], can_share: true }, { id: 2, name: 'Kiwi', org_id: null, accounts: [], can_share: true },
    { id: 3, name: 'Lecture', org_id: -16, accounts: [], can_share: false }]
  assert.deepEqual(shareableGroups(groups).map(g => g.id), [2, 5])
  // Règles en lot (accounts.ts) : un tiroir négatif se compare comme les autres.
  const spaces = [{ org_id: null, cm_role: 'admin' }, { org_id: -16, cm_role: 'editor' }]
  assert.equal(newGroupOrg([shared, kiwi], spaces), null)
  assert.equal(newGroupOrg([shared], spaces), undefined)
  assert.deepEqual(splitForGroup([shared, kiwi], -16), { send: [shared], otherOwner: [kiwi] })
})

test('sections de la page Comptes : la photo du groupe suit', () => {
  const list = [{ ...kiwi, needs_reconnect: false, name: 'kiwi' }]
  const s = sectionsOf(list, [{ id: 1, name: 'Kiwi', color: 'blue', avatar_url: 'https://cm/g.png', accounts: [{ platform: 'instagram', id: 1 }] }])
  assert.equal(s[0].kind === 'group' && s[0].group.avatar_url, 'https://cm/g.png')
})

test('Partagé avec moi : « Tout quitter » toujours possible quand la carte n\'a pas un seul groupe', () => {
  const g = { group_id: 1 }
  assert.equal(canLeaveAll({ groups: [g] }), false)                       // « Quitter » du groupe suffit
  assert.equal(canLeaveAll({ groups: [g, { group_id: 2 }] }), true)
  // Accès à toute une équipe pas encore migrée, sans groupe : la carte n'a aucune ligne, il faut pouvoir y renoncer.
  assert.equal(canLeaveAll({ groups: [], full_access: { role: 'editor' } }), true)
  assert.equal(canLeaveAll({ groups: [] }), true)
  assert.equal(canLeaveAll({ groups: [g], full_access: { role: 'admin' } }), true)
  assert.equal(canLeaveAll({ groups: [g], full_access: null }), false)
})

test('description d\'un groupe partagé avec moi : celle de la réponse, sinon celle de la session', () => {
  const groups = [{ id: 4, description: 'Comptes de revue Meta' }, { id: 5, description: null }]
  assert.equal(sharedGroupDescription({ group_id: 4 }, groups), 'Comptes de revue Meta')
  assert.equal(sharedGroupDescription({ group_id: 4, group_description: 'Autre' }, groups), 'Autre')
  assert.equal(sharedGroupDescription({ group_id: 5 }, groups), null)
  assert.equal(sharedGroupDescription({ group_id: 9 }, groups), null)
  assert.equal(sharedGroupDescription({ group_id: 4, group_description: '  ' }, groups), null)
})

test('photo d\'un groupe : la copie gardée par le serveur passe après la photo actuelle du compte', () => {
  const all = [kiwi, neuron, bare]
  // Copie faite à la création (adresse signée d'Instagram, expirée depuis) ; la photo du compte a été rafraîchie.
  const copy = { avatar_url: 'https://scontent.cdninstagram.com/old.jpg?oe=1', accounts: [kiwi, neuron] }
  assert.equal(groupPhoto(copy, all), 'https://cdn/kiwi.jpg')
  assert.deepEqual(groupPhotos(copy, all), ['https://cdn/kiwi.jpg', 'https://scontent.cdninstagram.com/old.jpg?oe=1'])
  assert.equal(hasOwnGroupPhoto(copy), false)                       // pas de « Reprendre la photo du compte »
  // Photo envoyée : d'abord elle, puis celle du compte si elle ne charge pas.
  const sent = { avatar_url: '/api/cm/groups/4/avatar?v=ab12', accounts: [kiwi] }
  assert.deepEqual(groupPhotos(sent, all), ['/api/cm/groups/4/avatar?v=ab12', 'https://cdn/kiwi.jpg'])
  assert.equal(hasOwnGroupPhoto(sent), true)
  // Groupe dont l'API me refuserait la photo envoyée : on ne la demande pas.
  assert.deepEqual(groupPhotos({ avatar_url: '/api/cm/groups/4/avatar?v=ab12', accounts: [] }, all, { known: false }), [])
  // Aperçu d'un lien d'invitation : l'adresse porte le jeton du lien, l'API la sert.
  const viaLink = '/api/cm/groups/4/avatar?v=ab12&t=jeton'
  assert.equal(isUploadedGroupPhoto(viaLink), true)
  assert.deepEqual(groupPhotos({ avatar_url: viaLink, accounts: [] }, all, { known: true }), [viaLink])
  assert.deepEqual(groupPhotos({ avatar_url: 'https://cdn/copie.jpg', accounts: [] }, all, { known: false }), ['https://cdn/copie.jpg'])
  // Sans compte avec photo : la copie reste le dernier recours.
  assert.deepEqual(groupPhotos({ avatar_url: 'https://cdn/copie.jpg', accounts: [bare] }, all), ['https://cdn/copie.jpg'])
  assert.equal(isUploadedGroupPhoto('https://cm.chapote.fr/api/cm/groups/12/avatar'), true)
  assert.equal(isUploadedGroupPhoto('/api/cm/groups/12/avatarx'), false)
  assert.equal(isUploadedGroupPhoto(null), false)
})
