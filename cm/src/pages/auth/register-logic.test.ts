import { test } from 'node:test'
import assert from 'node:assert/strict'
import { browserLocale, needsConfigReload, needsWidgetReset, pageContext, readyToSend, signupGuard, signupRefusal } from './register-logic.ts'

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

test('inscription : le contexte part avec le corps anti-robot', () => {
  const context = pageContext('register', { tz: 'Europe/Paris', languages: ['fr-FR', 'en'] })
  assert.deepEqual(signupGuard('jeton', '', 1_000, 4_500, context),
    { turnstile_token: 'jeton', website: '', elapsed_ms: 3_500, context: { origin: 'register', tz: 'Europe/Paris', langs: ['fr-FR', 'en'] } })
  assert.equal('context' in signupGuard('jeton', '', 1_000, 4_500), false)
})

test('contexte d’inscription : fuseau, langues et page d’origine', () => {
  assert.deepEqual(pageContext('login', { tz: 'America/Montreal', languages: ['fr-CA', 'fr-CA', ''], language: 'en' }),
    { origin: 'login', tz: 'America/Montreal', langs: ['fr-CA'] })
})

test('contexte d’inscription : langue du navigateur à défaut de liste, champs absents omis', () => {
  assert.deepEqual(pageContext('register', { languages: [], language: 'de-DE' }), { origin: 'register', langs: ['de-DE'] })
  assert.deepEqual(pageContext('register', { tz: null, languages: null, language: null }), { origin: 'register' })
})

test('contexte d’inscription : fuseau lu par Intl', () => {
  assert.equal(browserLocale().tz, Intl.DateTimeFormat().resolvedOptions().timeZone)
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

test('inscription : config publique relue quand le serveur exige un jeton qu’aucune clé lue ne permettait', () => {
  assert.equal(needsConfigReload(null, 'captcha_failed'), true)
  assert.equal(needsConfigReload('0x4AAA', 'captcha_failed'), false)
  assert.equal(needsConfigReload(undefined, 'captcha_failed'), false)
  assert.equal(needsConfigReload(null, 'signup_rejected'), false)
  assert.equal(needsConfigReload(null, null), false)
})
