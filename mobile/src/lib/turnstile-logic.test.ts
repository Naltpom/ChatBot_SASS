import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  parseTurnstileMessage, turnstileInitial, turnstileNavigation, turnstileReducer, turnstileUrl, type TurnstileState,
} from './turnstile-logic.ts'

const PAGE = 'https://cm.chapote.fr/api/cm/mobile/turnstile?lang=fr'

test('adresse de la page dans la langue de l’app', () => {
  assert.equal(turnstileUrl('https://cm.chapote.fr', 'fr'), PAGE)
  assert.equal(turnstileUrl('https://cm.chapote.fr/', 'en'), 'https://cm.chapote.fr/api/cm/mobile/turnstile?lang=en')
  assert.equal(turnstileUrl('https://cm.chapote.fr', 'de'), PAGE)
})

test('messages de la page lus, le reste ignoré', () => {
  assert.deepEqual(parseTurnstileMessage('{"type":"token","token":"abc"}'), { type: 'token', token: 'abc' })
  assert.deepEqual(parseTurnstileMessage('{"type":"error","code":"110200"}'), { type: 'error', code: '110200' })
  assert.deepEqual(parseTurnstileMessage('{"type":"error"}'), { type: 'error', code: '' })
  assert.deepEqual(parseTurnstileMessage('{"type":"expired"}'), { type: 'expired' })
  assert.deepEqual(parseTurnstileMessage('{"type":"interactive"}'), { type: 'interactive' })
  assert.deepEqual(parseTurnstileMessage('{"type":"no-key"}'), { type: 'no-key' })
  assert.equal(parseTurnstileMessage('{"type":"token","token":""}'), null)
  assert.equal(parseTurnstileMessage(JSON.stringify({ type: 'token', token: 'x'.repeat(4001) })), null)
  assert.equal(parseTurnstileMessage('{"type":"autre"}'), null)
  assert.equal(parseTurnstileMessage('null'), null)
  assert.equal(parseTurnstileMessage('pas du json'), null)
})

test('attente, jeton prêt, expiration puis nouveau jeton', () => {
  let s = turnstileInitial(true)
  assert.deepEqual(s, { status: 'waiting', token: null, visible: false, attempt: 0 })
  s = turnstileReducer(s, { type: 'token', token: 't1' })
  assert.deepEqual(s, { status: 'ready', token: 't1', visible: false, attempt: 0 })
  s = turnstileReducer(s, { type: 'expired' })
  assert.equal(s.status, 'waiting'); assert.equal(s.token, null)
  s = turnstileReducer(s, { type: 'token', token: 't2' })
  assert.equal(s.token, 't2')
})

test('geste demandé : la WebView s’affiche, puis se cache avec le jeton', () => {
  let s = turnstileReducer(turnstileInitial(true), { type: 'interactive' })
  assert.equal(s.visible, true); assert.equal(s.status, 'waiting')
  s = turnstileReducer(s, { type: 'token', token: 't' })
  assert.equal(s.visible, false); assert.equal(s.status, 'ready')
})

test('erreur ou page injoignable, puis « Réessayer » recharge la WebView', () => {
  for (const ev of [{ type: 'error', code: 'timeout' }, { type: 'load-failed' }] as const) {
    let s: TurnstileState = turnstileReducer(turnstileReducer(turnstileInitial(true), { type: 'token', token: 't' }), ev)
    assert.deepEqual(s, { status: 'error', token: null, visible: false, attempt: 0 })
    s = turnstileReducer(s, { type: 'retry' })
    assert.deepEqual(s, { status: 'waiting', token: null, visible: false, attempt: 1 })
  }
})

test('un jeton envoyé ne resert pas : nouveau chargement', () => {
  const s = turnstileReducer(turnstileReducer(turnstileInitial(true), { type: 'token', token: 't' }), { type: 'used' })
  assert.deepEqual(s, { status: 'waiting', token: null, visible: false, attempt: 1 })
})

test('formulaire « Créer » quitté : jeton et erreur oubliés, rien ne change s’il n’y avait rien', () => {
  const ready = turnstileReducer(turnstileInitial(true), { type: 'token', token: 't' })
  assert.deepEqual(turnstileReducer(ready, { type: 'reset' }), { status: 'waiting', token: null, visible: false, attempt: 0 })
  const failed = turnstileReducer(turnstileInitial(true), { type: 'error', code: '600010' })
  assert.deepEqual(turnstileReducer(failed, { type: 'reset' }), { status: 'waiting', token: null, visible: false, attempt: 0 })
  const shown = turnstileReducer(turnstileInitial(true), { type: 'interactive' })
  assert.equal(turnstileReducer(shown, { type: 'reset' }).visible, false)
  const idle = turnstileInitial(true)
  assert.equal(turnstileReducer(idle, { type: 'reset' }), idle)
  const off = turnstileInitial(false)
  assert.equal(turnstileReducer(off, { type: 'reset' }), off)
})

test('serveur sans clé ou build sans WebView : vérification coupée, plus rien ne change', () => {
  const off = turnstileReducer(turnstileInitial(true), { type: 'no-key' })
  assert.deepEqual(off, { status: 'off', token: null, visible: false, attempt: 0 })
  assert.equal(turnstileReducer(off, { type: 'retry' }), off)
  assert.equal(turnstileReducer(off, { type: 'token', token: 't' }), off)
  assert.equal(turnstileInitial(false).status, 'off')
})

test('navigation : la page et les cadres de Turnstile seulement', () => {
  assert.equal(turnstileNavigation(PAGE, PAGE, true), 'load')
  assert.equal(turnstileNavigation('https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x', PAGE, false), 'load')
  assert.equal(turnstileNavigation('about:blank', PAGE, false), 'load')
  assert.equal(turnstileNavigation('https://evil.test/', PAGE, false), 'block')
  assert.equal(turnstileNavigation('https://www.cloudflare.com/privacypolicy/', PAGE, true), 'external')
  assert.equal(turnstileNavigation('intent://x', PAGE, true), 'block')
  assert.equal(turnstileNavigation('about:blank', PAGE, true), 'block')
})
