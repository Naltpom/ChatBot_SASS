// FICHIER COPIÉ depuis shared/cm-core/rights.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { RIGHTS_LABEL, RIGHTS_WARNING, isRisky } from './rights.ts'

test('droits : œuvre protégée ou droits inconnus = risque ; domaine public ou non précisés : non', () => {
  assert.equal(isRisky('protected'), true)
  assert.equal(isRisky('unknown'), true)
  assert.equal(isRisky('public_domain'), false)
  assert.equal(isRisky(null), false)
  assert.equal(isRisky(undefined), false)
  assert.equal(isRisky(''), false)
})

test('droits : un libellé par valeur, avertissement inchangé', () => {
  assert.deepEqual(Object.keys(RIGHTS_LABEL).sort(), ['protected', 'public_domain', 'unknown'])
  assert.match(RIGHTS_WARNING, /^⚠️ Œuvre protégée : /)
})
