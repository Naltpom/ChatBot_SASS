// FICHIER COPIÉ depuis shared/cm-core/apps/content/planning/planning-nav.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { listPosition, swipeDirection, SWIPE_AXIS_RATIO, SWIPE_MIN_DX } from './planning-nav.ts'

const keys = ['a', 'b', 'c']

test('position : premier élément, pas de précédent', () => {
  assert.deepEqual(listPosition(keys, 'a'), { index: 0, total: 3, prev: null, next: 'b' })
})

test('position : élément du milieu', () => {
  assert.deepEqual(listPosition(keys, 'b'), { index: 1, total: 3, prev: 'a', next: 'c' })
})

test('position : dernier élément, pas de suivant ni de retour au début', () => {
  assert.deepEqual(listPosition(keys, 'c'), { index: 2, total: 3, prev: 'b', next: null })
})

test('position : élément seul, aucune navigation', () => {
  assert.deepEqual(listPosition(['a'], 'a'), { index: 0, total: 1, prev: null, next: null })
})

test('position : clé absente ou liste vide', () => {
  assert.equal(listPosition(keys, 'z'), null)
  assert.equal(listPosition([], 'a'), null)
})

test('position : clés numériques', () => {
  assert.deepEqual(listPosition([7, 3, 9], 3), { index: 1, total: 3, prev: 7, next: 9 })
})

test('seuil du glisser', () => {
  assert.equal(SWIPE_MIN_DX, 60)
  assert.equal(SWIPE_AXIS_RATIO, 1.5)
})

test('glisser trop court', () => {
  assert.equal(swipeDirection(0, 0), null)
  assert.equal(swipeDirection(-60, 0), null)
  assert.equal(swipeDirection(60, 0), null)
  assert.equal(swipeDirection(-61, 0), 'next')
})

test('glisser trop vertical', () => {
  assert.equal(swipeDirection(-90, 60), null)
  assert.equal(swipeDirection(90, -60), null)
  assert.equal(swipeDirection(-91, 60), 'next')
  assert.equal(swipeDirection(30, 200), null)
})

test('glisser vers la gauche = suivante, vers la droite = précédente', () => {
  assert.equal(swipeDirection(-120, 10), 'next')
  assert.equal(swipeDirection(120, -10), 'prev')
})
