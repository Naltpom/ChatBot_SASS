import { test } from 'node:test'
import assert from 'node:assert/strict'
import { confirmFailure, confirmNext, needsWidgetReset, readyToSend, signupGuard, signupRefusal } from './register-logic.ts'

test('inscription : rien n’est envoyé sans jeton quand une clé Turnstile est publiée', () => {
  assert.equal(readyToSend('0x4AAA', null), false)
  assert.equal(readyToSend('0x4AAA', 'jeton'), true)
})

test('inscription : envoi sans jeton quand la config publique ne publie pas de clé', () => {
  assert.equal(readyToSend(null, null), true)
  assert.equal(readyToSend('', null), true)
})

test('inscription : config publique pas encore lue, on attend', () => {
  assert.equal(readyToSend(undefined, null), false)
  assert.equal(readyToSend(undefined, 'jeton'), false)
})

test('inscription : corps anti-robot avec jeton, champ piège vide et temps passé sur le formulaire', () => {
  assert.deepEqual(signupGuard('jeton', '', 1_000, 4_500), { turnstile_token: 'jeton', website: '', elapsed_ms: 3_500 })
  assert.deepEqual(signupGuard(null, '', 1_000, 9_000), { turnstile_token: null, website: '', elapsed_ms: 8_000 })
  assert.equal(signupGuard(null, '', 5_000, 4_000).elapsed_ms, 0)
})

test('inscription : codes de refus de l’anti-robot reconnus, le reste laissé au message de l’API', () => {
  assert.equal(signupRefusal({ status: 400, data: { code: 'captcha_failed' } }), 'captcha_failed')
  assert.equal(signupRefusal({ status: 400, data: { code: 'signup_rejected' } }), 'signup_rejected')
  assert.equal(signupRefusal({ status: 400, data: { code: 'autre' } }), null)
  assert.equal(signupRefusal({ status: 409, data: { code: 'captcha_failed' } }), null)
  assert.equal(signupRefusal({ status: 400 }), null)
  assert.equal(signupRefusal(null), null)
})

test('inscription : nouveau défi Turnstile après un envoi raté qui portait un jeton', () => {
  assert.equal(needsWidgetReset('0x4AAA', 'jeton'), true)
  assert.equal(needsWidgetReset('0x4AAA', null), false)
  assert.equal(needsWidgetReset(null, null), false)
  assert.equal(needsWidgetReset(undefined, 'jeton'), false)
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
