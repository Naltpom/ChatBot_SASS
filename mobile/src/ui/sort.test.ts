import { test } from 'node:test'
import assert from 'node:assert/strict'
import { sortLabel } from './sort.ts'

test('sortLabel : flèche du sens sur le tri choisi', () => {
  assert.equal(sortLabel('Vues', true, 'desc'), 'Vues ↓')
  assert.equal(sortLabel('Vues', false, 'desc'), 'Vues')
})
