// FICHIER COPIÉ depuis shared/cm-core/spaces.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { defaultSpace, driveAlert, driveSpace, mainSpace, type SpaceLike } from './spaces.ts'
import { erasePath, storagePath } from './api-paths.ts'

// Cas du 30/11/2026 : comptes perso vides (Drive « pas nécessaire »), 16 comptes dans l'équipe créée au premier partage.
const spaces: SpaceLike[] = [
  { org_id: null, accounts: 0, owner: true, cm_role: 'admin', storage: { state: 'ok', not_needed: true } },
  { org_id: 4, accounts: 1, owner: false, cm_role: 'editor', storage: { state: 'ok' } },
  { org_id: 2, accounts: 0, owner: true, cm_role: 'admin', storage: { state: 'missing' } },
  { org_id: 3, accounts: 16, owner: true, cm_role: 'admin', storage: { state: 'missing' } },
]

test('l\'espace de mes comptes, jamais un espace vide', () => {
  assert.equal(mainSpace(spaces), 3)
  assert.equal(defaultSpace(spaces, undefined), 3)
  assert.equal(defaultSpace(spaces, null), 3)            // perso gardé mais vide : pas choisi
  assert.equal(defaultSpace(spaces, 2), 3)               // équipe vide gardée : pas choisie
  assert.equal(defaultSpace(spaces, 4), 4)               // espace partagé avec des comptes : gardé
  assert.equal(mainSpace([{ org_id: null, accounts: 2 }, { org_id: 3, accounts: 5, owner: true }]), null)
})

test('Stockage : le Drive de l\'espace des comptes ; alerte seulement là où il y a des comptes', () => {
  assert.equal(driveSpace(spaces, null), 3)
  assert.equal(driveSpace(spaces, 4), 4)
  assert.equal(driveSpace(spaces, null, null), null)     // demandé explicitement
  assert.equal(driveAlert(spaces[0]), null)
  assert.equal(driveAlert(spaces[2]), null)              // équipe vide : rien à relier
  assert.equal(driveAlert(spaces[3]), 'missing')
})

test('adresses de l\'API', () => {
  assert.equal(storagePath(null), '/api/cm/drive/storages')
  assert.equal(erasePath({ platform: 'tiktok', id: 7, org_id: 3 }, '', 'all'), '/api/cm/accounts/tiktok/7/erase?org_id=3&posts=all')
  assert.equal(erasePath({ platform: 'threads', id: 1 }, '/code'), '/api/cm/accounts/threads/1/erase/code')
})
