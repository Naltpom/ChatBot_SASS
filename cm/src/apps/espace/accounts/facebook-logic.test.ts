import { test } from 'node:test'
import assert from 'node:assert/strict'
import { initialSelection, pickedIds, refusedLines, returnedAccount } from './facebook-logic.ts'

const page = (id: string, can_publish = true, connected = false) => ({ id, can_publish, connected })

test('Pages cochées au départ : celles déjà connectées, sinon la seule où publier', () => {
  assert.deepEqual([...initialSelection([page('1', true, true), page('2'), page('3', false, true)])], ['1', '3'])
  assert.deepEqual([...initialSelection([page('1'), page('2', false)])], ['1'])
  assert.deepEqual([...initialSelection([page('1'), page('2')])], [])
  assert.deepEqual([...initialSelection([])], [])
})

test('Pages envoyées : dans l’ordre de la liste, sans les Pages disparues', () => {
  assert.deepEqual(pickedIds([page('a'), page('b'), page('c')], new Set(['c', 'a', 'z'])), ['a', 'c'])
})

test('reconnexion en lot : la Page attendue si elle est revenue, sinon la première', () => {
  const accounts = [{ platform: 'facebook', id: 4 }, { platform: 'facebook', id: 9 }]
  assert.equal(returnedAccount(accounts, { platform: 'facebook', id: 9 }), 9)
  assert.equal(returnedAccount(accounts, { platform: 'facebook', id: 7 }), 4)
  assert.equal(returnedAccount(accounts, { platform: 'tiktok', id: 9 }), 4)
  assert.equal(returnedAccount([], null), null)
})

test('Pages refusées : une ligne par Page', () => {
  assert.deepEqual(refusedLines([{ id: '1', name: 'Boulangerie', message: 'Déjà connectée ailleurs' }, { id: '2', message: 'Rôle insuffisant' }]),
    ['Boulangerie : Déjà connectée ailleurs', '2 : Rôle insuffisant'])
  assert.deepEqual(refusedLines(undefined), [])
})
