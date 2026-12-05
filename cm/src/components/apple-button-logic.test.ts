import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import {
  APPLE_REDIRECT_PATH, appleButtonBusy, appleInitConfig, appleScriptUrl, prepareAppleRequest, readAppleResponse,
  startAppleSignIn, type AppleInitConfig, type AppleRequest,
} from './apple-button-logic.ts'

test('script d’Apple dans la langue du site', () => {
  assert.equal(appleScriptUrl('fr'), 'https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/fr_FR/appleid.auth.js')
  assert.equal(appleScriptUrl('en'), 'https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/en_US/appleid.auth.js')
})

test('demande préparée : nonce brut, son SHA-256 en hexadécimal, state, neufs à chaque fois', async () => {
  const a = await prepareAppleRequest()
  const b = await prepareAppleRequest()
  assert.match(a.rawNonce, /^[0-9a-f]{64}$/)
  assert.match(a.state, /^[0-9a-f]{32}$/)
  assert.equal(a.hashedNonce, createHash('sha256').update(a.rawNonce).digest('hex'))
  assert.notEqual(a.rawNonce, b.rawNonce)
  assert.notEqual(a.state, b.state)
})

const req: AppleRequest = { rawNonce: 'brut', hashedNonce: 'empreinte', state: 'etat-1' }

test('init : fenêtre surgissante, nom et e-mail, retour sur /connexion de la même origine, nonce haché', () => {
  assert.equal(APPLE_REDIRECT_PATH, '/connexion')
  assert.deepEqual(appleInitConfig('com.exemple.web', 'https://cm.chapote.fr', req), {
    clientId: 'com.exemple.web', scope: 'name email', redirectURI: 'https://cm.chapote.fr/connexion', state: 'etat-1',
    nonce: 'empreinte', usePopup: true,
  })
})

test('réponse d’Apple lue : jeton, nom de la première autorisation, code', () => {
  const r = {
    authorization: { id_token: 'jwt', code: 'c0de', state: 'etat-1' },
    user: { email: 'x@privaterelay.appleid.com', name: { firstName: ' Ada ', lastName: 'Lovelace' } },
  }
  assert.deepEqual(readAppleResponse(r, 'etat-1'), { idToken: 'jwt', name: 'Ada Lovelace', code: 'c0de' })
})

test('réponse sans nom ni code : connexion suivante', () => {
  assert.deepEqual(readAppleResponse({ authorization: { id_token: 'jwt', state: 'etat-1' } }, 'etat-1'),
    { idToken: 'jwt', name: null, code: null })
})

test('réponse inattendue : state différent ou absent, jeton absent, forme inconnue → null', () => {
  assert.equal(readAppleResponse({ authorization: { id_token: 'jwt', state: 'autre' } }, 'etat-1'), null)
  assert.equal(readAppleResponse({ authorization: { id_token: 'jwt' } }, 'etat-1'), null)
  assert.equal(readAppleResponse({ authorization: { id_token: 'jwt', state: '' } }, ''), null)
  assert.equal(readAppleResponse({ authorization: { state: 'etat-1' } }, 'etat-1'), null)
  assert.equal(readAppleResponse({ authorization: { id_token: 42, state: 'etat-1' } }, 'etat-1'), null)
  assert.equal(readAppleResponse(null, 'etat-1'), null)
  assert.equal(readAppleResponse('jwt', 'etat-1'), null)
})

const config = appleInitConfig('com.exemple.web', 'https://cm.chapote.fr', req)

test('démarrage : init avec la config, puis signIn appelé sans attente, son résultat rendu', async () => {
  const calls: string[] = []
  let received: AppleInitConfig | null = null
  const response = { authorization: { id_token: 'jwt', state: 'etat-1' } }
  const pending = startAppleSignIn({
    init: c => { calls.push('init'); received = c },
    signIn: () => { calls.push('signIn'); return Promise.resolve(response) },
  }, config)
  assert.deepEqual(calls, ['init', 'signIn'])
  assert.equal(received, config)
  assert.equal(await pending, response)
})

test('démarrage : une exception d’init ou de signIn devient une promesse rejetée, sans lever', async () => {
  const boom = new Error('AppleID init failed')
  let signedIn = false
  const fromInit = startAppleSignIn({
    init: () => { throw boom },
    signIn: () => { signedIn = true; return Promise.resolve(null) },
  }, config)
  await assert.rejects(fromInit, e => e === boom)
  assert.equal(signedIn, false)

  const fromSignIn = startAppleSignIn({ init: () => {}, signIn: () => { throw boom } }, config)
  await assert.rejects(fromSignIn, e => e === boom)
})

test('aria-busy : vrai pendant un essai ou la préparation, faux une fois prêt ou si le script a échoué', () => {
  assert.equal(appleButtonBusy(false, false, ''), true)
  assert.equal(appleButtonBusy(true, false, ''), false)
  assert.equal(appleButtonBusy(true, true, ''), true)
  assert.equal(appleButtonBusy(false, true, ''), true)
  assert.equal(appleButtonBusy(false, false, 'Connexion avec Apple indisponible pour le moment : utilisez votre e-mail.'), false)
})
