import { test } from 'node:test'
import assert from 'node:assert/strict'
import { SENSITIVE_ATTRS, cleanPath, consentNeeded, getConsent, onConsent, setConsent, type Consent } from './analytics.ts'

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

test('zone sensible : exclue des clics et du film de PostHog, masquée par Clarity', () => {
  assert.deepEqual(SENSITIVE_ATTRS, { className: 'ph-no-capture', 'data-ph-mask': '', 'data-clarity-mask': 'True' })
})

test('choix sans stockage : annoncé et gardé pour la visite (la fenêtre d\'accord ne revient pas)', () => {
  const seen: Consent[] = []
  const off = onConsent(c => { seen.push(c) })
  setConsent('non')
  off()
  assert.deepEqual(seen, ['non'])
  assert.equal(getConsent(), 'non')
})
