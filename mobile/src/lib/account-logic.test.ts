import { test } from 'node:test'
import assert from 'node:assert/strict'
import { passwordSection } from './account-logic.ts'

test('section « Mot de passe » selon le fournisseur du compte', () => {
  assert.equal(passwordSection('local'), 'form')
  assert.equal(passwordSection('google'), 'google')
  assert.equal(passwordSection('apple'), 'apple')
})

test('fournisseur inconnu ou absent : formulaire, comme un compte local', () => {
  assert.equal(passwordSection('microsoft'), 'form')
  assert.equal(passwordSection(undefined), 'form')
  assert.equal(passwordSection(null), 'form')
})
