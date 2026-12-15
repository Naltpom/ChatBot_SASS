import { test } from 'node:test'
import assert from 'node:assert/strict'
import { safeNextPath } from './next-path.ts'

test('safeNextPath garde un chemin du site', () => {
  assert.equal(safeNextPath('/avis'), '/avis')
  assert.equal(safeNextPath('/partage?groupe=3#x'), '/partage?groupe=3#x')
  assert.equal(safeNextPath(null), '/')
})

test('safeNextPath refuse ce qui mène hors du site', () => {
  for (const bad of ['//exemple.com', '/\\exemple.com', '/\\/exemple.com', '/\t/exemple.com', '/\n/exemple.com', 'https://exemple.com', 'javascript:alert(1)', ''])
    assert.equal(safeNextPath(bad), '/', JSON.stringify(bad))
})
