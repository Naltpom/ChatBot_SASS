import { test } from 'node:test'
import assert from 'node:assert/strict'
import { NAV_LISTS_MAX, navList, saveNavList } from './nav-store.ts'

test('nav-store : liste retrouvée par son jeton, copiée à l’enregistrement', () => {
  const ids = [3, 1, 2]
  const token = saveNavList(ids)
  ids.push(9)
  assert.deepEqual(navList(token), [3, 1, 2])
  assert.notEqual(saveNavList([3, 1, 2]), token)
})

test('nav-store : sans jeton ou jeton inconnu, pas de liste', () => {
  assert.equal(navList(undefined), null)
  assert.equal(navList(null), null)
  assert.equal(navList(''), null)
  assert.equal(navList('inconnu-1'), null)
})

test('nav-store : les listes les plus anciennes sont oubliées', () => {
  const first = saveNavList([1])
  const tokens = Array.from({ length: NAV_LISTS_MAX }, (_, i) => saveNavList([i]))
  assert.equal(navList(first), null)
  assert.deepEqual(navList(tokens[0]), [0])
  assert.deepEqual(navList(tokens.at(-1)), [NAV_LISTS_MAX - 1])
})
