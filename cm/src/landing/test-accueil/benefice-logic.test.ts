import { test } from 'node:test'
import assert from 'node:assert/strict'
import { autourDuNombre } from './benefice-logic.ts'

test('autourDuNombre : nombre en tête, au milieu, en fin', () => {
  assert.deepEqual(autourDuNombre('{n} plateformes'), ['', ' plateformes'])
  assert.deepEqual(autourDuNombre('plus que {n} onglet'), ['plus que ', ' onglet'])
  assert.deepEqual(autourDuNombre('copier-coller : {n}'), ['copier-coller : ', ''])
})

test('autourDuNombre : sans {n}, tout le texte après', () => {
  assert.deepEqual(autourDuNombre('plateformes'), ['', 'plateformes'])
  assert.deepEqual(autourDuNombre(''), ['', ''])
})
