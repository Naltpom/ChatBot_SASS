import { test } from 'node:test'
import assert from 'node:assert/strict'
import { confirmFailure, confirmNext, confirmToken, stripConfirmToken } from './confirm-email-logic.ts'
import { isUnreachable } from '../../../lib/unreachable.ts'

function fakeHistory(state: unknown = { key: 'k' }) {
  const calls: [unknown, string, string][] = []
  return { calls, history: { state, replaceState: (s: unknown, u: string, url: string) => { calls.push([s, u, url]) } } }
}

test('serveur injoignable : réseau, statut absent ou 5xx ; les autres statuts sont des refus', () => {
  assert.equal(isUnreachable({ status: 0 }), true)
  assert.equal(isUnreachable({ status: 500 }), true)
  assert.equal(isUnreachable({ status: 503 }), true)
  assert.equal(isUnreachable(new TypeError('Failed to fetch')), true)
  assert.equal(isUnreachable(null), true)
  assert.equal(isUnreachable({ status: 400 }), false)
  assert.equal(isUnreachable({ status: 429 }), false)
})

test('confirmation de l’adresse : lien refusé ou serveur injoignable', () => {
  assert.equal(confirmFailure({ status: 401 }), 'invalid')
  assert.equal(confirmFailure({ status: 422 }), 'invalid')
  assert.equal(confirmFailure({ status: 0 }), 'unavailable')
  assert.equal(confirmFailure({ status: 503 }), 'unavailable')
  assert.equal(confirmFailure(new Error('x')), 'unavailable')
})

test('confirmation de l’adresse : page proposée ensuite', () => {
  assert.equal(confirmNext(false, null), 'login')
  assert.equal(confirmNext(true, 'waitlist'), 'waitlist')
  assert.equal(confirmNext(true, 'ok'), 'planning')
  assert.equal(confirmNext(true, undefined), 'planning')
})

test('jeton du lien : lu dans les paramètres, espaces retirés, vide s’il manque', () => {
  assert.equal(confirmToken('?token=abc'), 'abc')
  assert.equal(confirmToken('?token=%20abc%20&x=1'), 'abc')
  assert.equal(confirmToken('?token='), '')
  assert.equal(confirmToken(''), '')
})

test('jeton retiré de l’adresse sans nouvelle entrée d’historique, état du routeur gardé', () => {
  const { calls, history } = fakeHistory({ key: 'k' })
  assert.equal(stripConfirmToken({ pathname: '/confirmer-email', search: '?token=abc', hash: '' }, history), 'abc')
  assert.deepEqual(calls, [[{ key: 'k' }, '', '/confirmer-email']])
})

test('adresse nettoyée aussi avec une barre finale, une ancre gardée, et un lien sans jeton', () => {
  const a = fakeHistory()
  assert.equal(stripConfirmToken({ pathname: '/confirmer-email/', search: '?token=abc', hash: '#x' }, a.history), 'abc')
  assert.equal(a.calls[0][2], '/confirmer-email/#x')
  const b = fakeHistory()
  assert.equal(stripConfirmToken({ pathname: '/confirmer-email', search: '?utm=1', hash: '' }, b.history), '')
  assert.equal(b.calls.length, 1)
})

test('rien n’est touché ailleurs que sur la page de confirmation, ni sans paramètres', () => {
  const { calls, history } = fakeHistory()
  assert.equal(stripConfirmToken({ pathname: '/connexion', search: '?token=abc', hash: '' }, history), null)
  assert.equal(stripConfirmToken({ pathname: '/confirmer-email', search: '', hash: '' }, history), null)
  assert.equal(calls.length, 0)
})
