import { test } from 'node:test'
import assert from 'node:assert/strict'
import { followsColor, shouldOfferIcon } from './icon-logic.ts'

test('sans préférence enregistrée, l’interrupteur suit l’icône du moment', () => {
  assert.equal(followsColor(null, true), true)
  assert.equal(followsColor(null, false), false)
})

test('une préférence enregistrée l’emporte sur l’état de l’icône (éteint reste éteint)', () => {
  assert.equal(followsColor('off', true), false)
  assert.equal(followsColor('on', false), true)
})

test('on ne propose l’icône que si l’interrupteur est allumé et le module présent', () => {
  assert.equal(shouldOfferIcon(true, true), true)
  assert.equal(shouldOfferIcon(false, true), false)
  assert.equal(shouldOfferIcon(true, false), false)
})
