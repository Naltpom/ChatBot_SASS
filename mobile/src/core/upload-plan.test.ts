// FICHIER COPIÉ depuis shared/cm-core/upload-plan.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { COVER_MAX_BYTES, partPlan } from './upload-plan.ts'

test('morceaux : tout le fichier, le dernier plus court', () => {
  const plan = partPlan(10, 4)
  assert.deepEqual(plan, [{ index: 0, start: 0, length: 4 }, { index: 1, start: 4, length: 4 }, { index: 2, start: 8, length: 2 }])
  assert.equal(partPlan(8, 4).length, 2)
  assert.deepEqual(partPlan(0, 4), [])
  assert.deepEqual(partPlan(5, 0), [])
  // Repli du site sans part_size (part_size || taille) : un seul morceau.
  assert.deepEqual(partPlan(5, 5), [{ index: 0, start: 0, length: 5 }])
})

test('morceaux : autant que le serveur en attend (⌈taille / part_size⌉)', () => {
  for (const [size, part] of [[1, 1], [9, 3], [10, 3], [8 * 1024 * 1024 + 1, 1024 * 1024]]) {
    const plan = partPlan(size, part)
    assert.equal(plan.length, Math.ceil(size / part))
    assert.equal(plan.reduce((n, p) => n + p.length, 0), size)
  }
})

test('couverture : 8 Mo au plus', () => {
  assert.equal(COVER_MAX_BYTES, 8 * 1024 * 1024)
})
