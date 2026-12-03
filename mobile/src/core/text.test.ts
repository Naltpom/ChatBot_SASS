// FICHIER COPIÉ depuis shared/cm-core/text.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fold, isEmail, isEmailStrict } from './text.ts'

test('fold : sans accents, minuscules, @ de tête retiré sauf { at: false }', () => {
  assert.equal(fold('@Élodie Crème'), 'elodie creme')
  assert.equal(fold('@Élodie', { at: false }), '@elodie')
  assert.equal(fold('a@b'), 'a@b')                 // seul le @ de tête part
  assert.equal(fold(''), '')
})

test('isEmail (large) et isEmailStrict (domaine de 2 lettres au moins)', () => {
  assert.equal(isEmail('a@b.fr'), true)
  assert.equal(isEmail('  a@b.c '), true)
  assert.equal(isEmail('a@b'), false)
  assert.equal(isEmail('a b@c.fr'), false)
  assert.equal(isEmailStrict(' toi@exemple.fr '), true)
  assert.equal(isEmailStrict('toi@gmail.c'), false)
  assert.equal(isEmailStrict('toi@gmail'), false)
  assert.equal(isEmailStrict('toi.gmail.com'), false)
})
