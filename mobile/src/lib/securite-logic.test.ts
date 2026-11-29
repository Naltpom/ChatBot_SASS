import { test } from 'node:test'
import assert from 'node:assert/strict'
import { appLabel, recoveryFirst, shownCount } from './securite-logic.ts'

test('où une connexion a été ouverte', () => {
  assert.equal(appLabel('cm-mobile', 'mobile'), 'Application Chapote CM')
  assert.equal(appLabel(null, 'mobile'), 'Application Chapote CM')
  assert.equal(appLabel('cm', 'web'), 'Site Chapote CM')
  assert.equal(appLabel('chapote', 'web'), 'chapote.fr')
  assert.equal(appLabel('inconnu', 'web'), '')
})

test('liste d’appareils : tout jusqu’à 6, sinon 5 et « Afficher les autres »', () => {
  assert.equal(shownCount(3, false), 3)
  assert.equal(shownCount(6, false), 6)
  assert.equal(shownCount(7, false), 5)
  assert.equal(shownCount(40, true), 40)
})

test('connexion dans l’app : code de secours d’office sans application d’authentification', () => {
  assert.equal(recoveryFirst({ totp: false, recovery: true }), true)
  assert.equal(recoveryFirst({ totp: true, recovery: true }), false)
  assert.equal(recoveryFirst({ totp: false, recovery: false }), false)
})
