// FICHIER COPIÉ depuis shared/cm-core/socle/spaces.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { drawerKey, driveAlert, isShared, myDrawer, ownerName, parseDrawer, type SpaceLike } from './spaces.ts'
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
  assert.equal(isShared(3, spaces), true)                   // ancien identifiant d'équipe gardé : pas le mien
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

test('Drive à relier : seulement le mien, s\'il a déjà un Drive et des comptes', () => {
  assert.equal(driveAlert(spaces[0]), null)                 // aucun Drive relié : jamais proposé
  assert.equal(driveAlert({ ...spaces[0], storage: { state: 'missing', drive_available: true } }), 'missing')
  assert.equal(driveAlert({ ...spaces[0], storage: { state: 'missing', drive_available: false } }), null)
  assert.equal(driveAlert({ ...spaces[1], storage: { state: 'missing', drive_available: true } }), null)  // Drive d'une autre personne
  assert.equal(driveAlert({ org_id: null, accounts: 0, storage: { state: 'missing', drive_available: true } }), null)
  assert.equal(driveAlert({ org_id: null, accounts: 3, storage: { state: 'missing', drive_available: true, not_needed: true } }), null)
  assert.equal(driveAlert({ org_id: 3, owner: true, accounts: 3, storage: { state: 'full' } }), null)  // jamais un id d'équipe
})

test('stockage Chapote : plein ou presque plein signalé, jamais « Drive à relier »', () => {
  const chapote = (state: string, drive_available = false): SpaceLike => ({ org_id: null, owner: true, accounts: 3,
    storage: { provider: 'chapote', state, drive_available } })
  assert.equal(driveAlert(chapote('ok')), null)
  assert.equal(driveAlert(chapote('almost_full')), 'almost_full')
  assert.equal(driveAlert(chapote('full')), 'full')
  assert.equal(driveAlert(chapote('full', true)), 'full')
  assert.equal(driveAlert(chapote('missing')), null)
})

test('adresses de l\'API (tiroir négatif compris)', () => {
  assert.equal(storagePath(null), '/api/cm/drive/storages')
  assert.equal(erasePath({ platform: 'tiktok', id: 7, org_id: -3 }, '', 'all'), '/api/cm/accounts/tiktok/7/erase?org_id=-3&posts=all')
  assert.equal(erasePath({ platform: 'threads', id: 1 }, '/code'), '/api/cm/accounts/threads/1/erase/code')
})
