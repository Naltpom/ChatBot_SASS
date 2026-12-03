import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cleanPath, consentNeeded, getConsent } from './analytics.ts'

test('chemins : identifiants regroupés, paramètres retirés', () => {
  assert.equal(cleanPath('/brouillon/123/lancer'), '/brouillon/:id/lancer')
  assert.equal(cleanPath('/api/cm/posts/42/submit?org=3'), '/api/cm/posts/:id/submit')
  assert.equal(cleanPath('/x/0f8fad5b-d9cb-469f-a165-70867728950e'), '/x/:id')
  assert.equal(cleanPath('/planning'), '/planning')
  assert.equal(cleanPath('/v2/stats'), '/v2/stats')
})

test('sans clé ni navigateur : rien à demander, pas de choix', () => {
  assert.equal(consentNeeded(), false)
  assert.equal(getConsent(), null)
})
