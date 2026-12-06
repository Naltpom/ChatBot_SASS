import { test } from 'node:test'
import assert from 'node:assert/strict'
import { authMethodBadge, confirmationBadge } from './beta-admin-logic.ts'

test('méthode d’inscription : Google, Apple, E-mail', () => {
  assert.deepEqual(authMethodBadge('google'), { label: 'Google', tone: 'method' })
  assert.deepEqual(authMethodBadge('apple'), { label: 'Apple', tone: 'method' })
  assert.deepEqual(authMethodBadge('local'), { label: 'E-mail', tone: 'method' })
})

test('méthode inconnue : « Autre », neutre', () => {
  assert.deepEqual(authMethodBadge('facebook'), { label: 'Autre', tone: 'neutral' })
  assert.deepEqual(authMethodBadge('GOOGLE'), { label: 'Autre', tone: 'neutral' })
})

test('méthode absente de la réponse : pas de pastille', () => {
  assert.equal(authMethodBadge(undefined), null)
  assert.equal(authMethodBadge(null), null)
  assert.equal(authMethodBadge(''), null)
})

test('adresse e-mail confirmée ou non', () => {
  assert.deepEqual(confirmationBadge(true), { label: 'Confirmé', tone: 'ok' })
  assert.deepEqual(confirmationBadge(false), { label: 'Non confirmé', tone: 'warn' })
  assert.equal(confirmationBadge(undefined), null)
  assert.equal(confirmationBadge(null), null)
})
