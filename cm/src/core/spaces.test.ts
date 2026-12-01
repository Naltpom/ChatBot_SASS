// FICHIER COPIÉ depuis shared/cm-core/spaces.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { drawerKey, driveAlert, homeDrawer, homeSpace, isShared, ownDrawer, myDrawer, ownerName, parseDrawer, type SpaceLike } from './spaces.ts'
import { erasePath, storagePath } from './api-paths.ts'

// Après la fusion du 01/12/2026 : mon tiroir (null) + un tiroir par personne qui m'a partagé un groupe (-N).
const spaces: SpaceLike[] = [
  { org_id: null, name: null, owner: true, accounts: 16, cm_role: 'admin', storage: { state: 'missing' } },
  { org_id: -16, name: 'Comptes de Meta Review', owner: false, owner_name: 'Meta Review', accounts: 1, cm_role: 'editor', storage: { state: 'missing' } },
  { org_id: -42, name: 'Comptes de Léa', owner: false, accounts: 2, cm_role: 'viewer' },
]

test('mon tiroir, tiroirs partagés et nom de leur propriétaire', () => {
  assert.equal(myDrawer(spaces)?.accounts, 16)
  assert.equal(isShared(null, spaces), false)
  assert.equal(isShared(-16, spaces), true)
  assert.equal(isShared(-99), true)                         // inconnu : jamais pris pour le mien
  assert.equal(ownerName(spaces[0]), null)
  assert.equal(ownerName(spaces[1]), 'Meta Review')
  assert.equal(ownerName(spaces[2]), 'Léa')                 // sans owner_name : « Comptes de » retiré
})

test('identifiants de tiroir lus dans une adresse : négatifs acceptés', () => {
  assert.equal(parseDrawer('perso'), null)
  assert.equal(parseDrawer('-16'), -16)
  assert.equal(parseDrawer('3'), 3)
  assert.equal(parseDrawer(''), undefined)
  assert.equal(parseDrawer('0'), undefined)
  assert.equal(parseDrawer('abc'), undefined)
  assert.equal(parseDrawer(undefined), undefined)
  assert.equal(drawerKey(null), 'perso')
  assert.equal(drawerKey(-16), '-16')
})

test('Drive : seulement le mien, et seulement si j\'ai des comptes', () => {
  assert.equal(driveAlert(spaces[0]), 'missing')
  assert.equal(driveAlert(spaces[1]), null)                 // Drive d'une autre personne : son affaire
  assert.equal(driveAlert({ org_id: null, accounts: 0, storage: { state: 'missing' } }), null)
  assert.equal(driveAlert({ org_id: null, accounts: 3, storage: { state: 'missing', not_needed: true } }), null)
  assert.equal(driveAlert({ org_id: null, accounts: 3, storage: { state: 'full' } }), 'full')
})

test('transition : mes comptes encore dans mon équipe (Nathan au 01/12/2026)', () => {
  // Perso vide (Drive en double, « not_needed »), 16 comptes dans l'équipe 3 dont je suis propriétaire, et l'équipe 4
  // d'une autre personne où je suis admin d'un groupe.
  const before: SpaceLike[] = [
    { org_id: null, owner: true, accounts: 0, cm_role: 'admin', storage: { state: 'ok', not_needed: true } },
    { org_id: 3, owner: true, accounts: 16, cm_role: 'admin', storage: { state: 'almost_full' } },
    { org_id: 4, owner: false, accounts: 1, cm_role: 'admin', storage: { state: 'ok' } },
  ]
  assert.equal(homeDrawer(before), 3)                       // nouveau compte, Drive, bibliothèque : avec les autres
  assert.equal(homeSpace(before)?.accounts, 16)
  assert.equal(driveAlert(homeSpace(before)), 'almost_full')  // mon équipe presque pleine : signalée
  assert.equal(driveAlert({ ...before[2], storage: { state: 'full' } }), null)  // l'équipe d'une autre personne : jamais
  // Après la migration : tout est dans mon tiroir.
  assert.equal(homeDrawer(spaces), null)
  assert.equal(homeSpace(spaces), spaces[0])
  // Mon tiroir a déjà des comptes : il reste le bon, même si une équipe à moi en a aussi.
  assert.equal(homeDrawer([{ org_id: null, owner: true, accounts: 2 }, { org_id: 3, owner: true, accounts: 5 }]), null)
  // Deux équipes à moi avec des comptes : rien à deviner, mon tiroir.
  assert.equal(homeDrawer([{ org_id: null, owner: true, accounts: 0 }, { org_id: 3, owner: true, accounts: 5 }, { org_id: 5, owner: true, accounts: 1 }]), null)
  // Une équipe à moi mais vide, ou un tiroir partagé (-N) : jamais pris.
  assert.equal(homeDrawer([{ org_id: null, owner: true, accounts: 0 }, { org_id: 3, owner: true, accounts: 0 }]), null)
  assert.equal(homeDrawer([{ org_id: null, owner: true, accounts: 0 }, { org_id: -16, owner: false, accounts: 4 }]), null)
  assert.equal(homeDrawer([]), null)
  // Adresse Google rattachée : à moi (mon tiroir, mon équipe) ou à une autre personne (« Relier à ma bibliothèque »).
  assert.equal(ownDrawer(before, null), true)
  assert.equal(ownDrawer(before, 3), true)
  assert.equal(ownDrawer(before, 4), false)
  assert.equal(ownDrawer(before, -16), false)
  assert.equal(ownDrawer(before, 99), false)
})

test('adresses de l\'API (tiroir négatif compris)', () => {
  assert.equal(storagePath(null), '/api/cm/drive/storages')
  assert.equal(erasePath({ platform: 'tiktok', id: 7, org_id: -3 }, '', 'all'), '/api/cm/accounts/tiktok/7/erase?org_id=-3&posts=all')
  assert.equal(erasePath({ platform: 'threads', id: 1 }, '/code'), '/api/cm/accounts/threads/1/erase/code')
})
