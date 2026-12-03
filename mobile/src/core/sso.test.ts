// FICHIER COPIÉ depuis shared/cm-core/sso.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { APPLE_APP_BUNDLE_ID, appleAppEnabled, appleCancelled, appleFullName, appleLoginBody, appleWebClientId, ssoSource, toHex } from './sso.ts'

test('boutons Apple : site si un identifiant de service, app si son bundle est accepté', () => {
  assert.equal(appleWebClientId({ apple_web_client_id: ' fr.chapote.cm.web ' }), 'fr.chapote.cm.web')
  assert.equal(appleWebClientId({ apple_web_client_id: null }), null)
  assert.equal(appleWebClientId({}), null)          // serveur plus ancien
  assert.equal(appleWebClientId(null), null)
  // L'app : seulement la vraie app, sans attendre le serveur (règle 4.8 : Apple toujours à côté de Google).
  assert.equal(appleAppEnabled(APPLE_APP_BUNDLE_ID), true)
  assert.equal(appleAppEnabled('host.exp.Exponent'), false)   // Expo Go
  assert.equal(appleAppEnabled(null), false)
  assert.equal(appleAppEnabled(undefined), false)
})

test('nonce : hexadécimal minuscule, et l’empreinte SHA-256 est celle que vérifie le serveur', () => {
  assert.equal(toHex(new Uint8Array([0, 15, 16, 255])), '000f10ff')
  assert.equal(toHex(new Uint8Array(32).map((_, i) => i * 7)).length, 64)
  // Le serveur compare le nonce du jeton à hashlib.sha256(raw.encode()).hexdigest() : même écriture.
  assert.equal(toHex(new Uint8Array(createHash('sha256').update('abc').digest())),
    'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
})

test('nom de la 1re autorisation et corps de la requête', () => {
  assert.equal(appleFullName(' Ana ', 'Martin'), 'Ana Martin')
  assert.equal(appleFullName('Ana', null), 'Ana')
  assert.equal(appleFullName('', '  '), null)
  assert.equal(appleFullName(undefined, undefined), null)
  assert.equal(appleFullName('A'.repeat(100), 'B'.repeat(100))?.length, 120)
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', 'Ana Martin'), { id_token: 'jwt', nonce: 'n0nce', name: 'Ana Martin' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', null), { id_token: 'jwt', nonce: 'n0nce' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', null, 'c0de'), { id_token: 'jwt', nonce: 'n0nce', authorization_code: 'c0de' })
})

test('annulation par la personne : site et app', () => {
  assert.equal(appleCancelled({ error: 'popup_closed_by_user' }), true)
  assert.equal(appleCancelled({ error: 'user_cancelled_authorize' }), true)
  assert.equal(appleCancelled({ code: 'ERR_REQUEST_CANCELED' }), true)
  assert.equal(appleCancelled({ code: 'ERR_REQUEST_FAILED' }), false)
  assert.equal(appleCancelled(new Error('réseau')), false)
  assert.equal(appleCancelled(null), false)
})

test('comptes gérés par un fournisseur', () => {
  assert.equal(ssoSource('google'), 'google')
  assert.equal(ssoSource('apple'), 'apple')
  assert.equal(ssoSource('local'), null)
  assert.equal(ssoSource(undefined), null)
})
