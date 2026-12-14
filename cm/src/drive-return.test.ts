import { test } from 'node:test'
import assert from 'node:assert/strict'
import { driveReturnTarget } from './drive-return.ts'

test('retour après la connexion du Drive : la page d’origine, jamais une adresse extérieure', () => {
  assert.equal(driveReturnTarget('/reglages/stockage'), '/reglages/stockage')
  assert.equal(driveReturnTarget('/bibliotheque?x=1'), '/bibliotheque?x=1')
  assert.equal(driveReturnTarget('//evil.example'), '/bibliotheque')
  assert.equal(driveReturnTarget('https://evil.example'), '/bibliotheque')
  assert.equal(driveReturnTarget('/\\evil.example'), '/bibliotheque')
  assert.equal(driveReturnTarget('/drive/callback'), '/bibliotheque')
  assert.equal(driveReturnTarget(''), '/bibliotheque')
  assert.equal(driveReturnTarget(null), '/bibliotheque')
})
