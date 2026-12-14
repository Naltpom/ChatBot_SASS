// FICHIER COPIÉ depuis shared/cm-core/apps/espace/accounts/meta-testers.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  META_TESTER_CODE, TESTER_INVITE_URL, askTesterUsername, callbackReport, cleanTesterUsername, isTesterPlatform,
  showTesterHelp, testerFailurePath, testerHelpFor,
} from './meta-testers.ts'

test('pages d’invitation', () => {
  assert.equal(TESTER_INVITE_URL.instagram, 'https://www.instagram.com/accounts/manage_access/')
  assert.equal(TESTER_INVITE_URL.threads, 'https://www.threads.com/settings/account')
  assert.equal(testerFailurePath('threads'), '/api/cm/threads/oauth/failure')
  assert.ok(isTesterPlatform('threads') && !isTesterPlatform('facebook') && !isTesterPlatform('tiktok'))
})

test('aide testeur : refus de Meta vu par l’API ou erreur au retour', () => {
  assert.equal(showTesterHelp('instagram', { apiCode: META_TESTER_CODE }), true)
  assert.equal(showTesterHelp('threads', { callbackError: 'invalid_request' }), true)
  assert.equal(showTesterHelp('threads', { callbackErrorCode: '1349245' }), true)
  assert.equal(showTesterHelp('instagram', { callbackError: 'access_denied' }), false)
  assert.equal(showTesterHelp('instagram', { apiCode: 'account_taken' }), false)
  assert.equal(showTesterHelp('instagram', {}), false)
  assert.equal(showTesterHelp('tiktok', { apiCode: META_TESTER_CODE, callbackError: 'x' }), false)
})

test('plateforme de l’aide à montrer à la place du texte d’erreur', () => {
  assert.equal(testerHelpFor('threads', { apiCode: META_TESTER_CODE }), 'threads')
  assert.equal(testerHelpFor('instagram', { callbackError: 'server_error' }), 'instagram')
  assert.equal(testerHelpFor('instagram', { callbackError: 'access_denied' }), null)
  assert.equal(testerHelpFor('instagram', { apiCode: 'account_taken' }), null)
  assert.equal(testerHelpFor('drive', { callbackError: 'x' }), null)
})

test('champ pseudo : seulement si l’API ne le connaît pas', () => {
  assert.equal(askTesterUsername('instagram', { apiCode: META_TESTER_CODE, usernameKnown: false }), true)
  assert.equal(askTesterUsername('instagram', { apiCode: META_TESTER_CODE, usernameKnown: true }), false)
  assert.equal(askTesterUsername('threads', { callbackError: 'server_error' }), true)
  assert.equal(askTesterUsername('threads', { callbackError: 'access_denied' }), false)
})

test('erreur du retour à signaler aux admins', () => {
  assert.equal(callbackReport('threads', { callbackError: 'invalid_request', callbackErrorCode: '1349245' }), 'invalid_request (1349245)')
  assert.equal(callbackReport('instagram', { callbackError: 'server_error' }), 'server_error')
  assert.equal(callbackReport('instagram', { callbackError: 'access_denied' }), null)
  assert.equal(callbackReport('instagram', {}), null)
  assert.equal(callbackReport('youtube', { callbackError: 'x' }), null)
  assert.equal(callbackReport('instagram', { callbackError: 'e'.repeat(400) })?.length, 300)
})

test('pseudo saisi', () => {
  assert.equal(cleanTesterUsername('  @ghost.hands_2 '), 'ghost.hands_2')
  assert.equal(cleanTesterUsername('pas un pseudo'), null)
  assert.equal(cleanTesterUsername(''), null)
  assert.equal(cleanTesterUsername('@'), null)
  assert.equal(cleanTesterUsername('a'.repeat(31)), null)
  assert.equal(cleanTesterUsername('été'), null)
})
