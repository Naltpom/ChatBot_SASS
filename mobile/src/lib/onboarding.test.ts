// Nombre d'étapes de l'inscription : le même sur chaque écran, Google Drive compté seulement s'il est montré.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { stepTotal } from './onboarding.ts'

test('inscription : 3 étapes sans Drive, 4 avec', () => {
  assert.equal(stepTotal(false), 3)
  assert.equal(stepTotal(true), 4)
})
