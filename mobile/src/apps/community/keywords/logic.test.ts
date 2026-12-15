import { test } from 'node:test'
import assert from 'node:assert/strict'
import { ruleName, ruleWebOnly } from './logic.ts'

test('ruleWebOnly : étiquettes, une fois par publication, mot exact ou sans mot = lecture seule', () => {
  assert.equal(ruleWebOnly({ words: ['BETA'] }), false)
  assert.equal(ruleWebOnly({ words: ['BETA'], match: 'word', flags: [], per_post: false }), false)
  assert.equal(ruleWebOnly({ words: [], flags: ['demande_partition'] }), true)
  assert.equal(ruleWebOnly({ words: ['SHEET'], per_post: true }), true)
  assert.equal(ruleWebOnly({ words: ['SHEET'], match: 'exact' }), true)
  assert.equal(ruleWebOnly({ words: [] }), true)
  assert.equal(ruleName({ words: [], flags: ['demande_partition'] }), '#demande_partition')
  assert.equal(ruleName({ words: ['SHEET', 'PDF'], flags: ['x'] }), 'SHEET, PDF')
})

