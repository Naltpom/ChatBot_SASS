// FICHIER COPIÉ depuis shared/cm-core/sso.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import {
  APPLE_LOGIN_PATH, APPLE_NAME_MAX, appleAppEnabled, appleCancelled, appleFullName, appleLoginBody, appleWebClientId,
  passwordSection, toHex, turnstileSiteKey,
} from './sso.ts'
import type { PublicConfig } from './sso.ts'

test('chemin de connexion', () => {
  assert.equal(APPLE_LOGIN_PATH, '/api/auth/apple')
})

test('bouton du site : seulement avec un Services ID', () => {
  assert.equal(appleWebClientId({ apple_web_client_id: ' fr.chapote.cm.web ' }), 'fr.chapote.cm.web')
  assert.equal(appleWebClientId({ apple_web_client_id: '  ' }), null)
  assert.equal(appleWebClientId({ apple_web_client_id: null }), null)
  assert.equal(appleWebClientId({}), null)
  assert.equal(appleWebClientId(null), null)
})

test('bouton de l’app : seulement si son identifiant est une audience du serveur', () => {
  const cfg: PublicConfig = {
    google_client_id: null, app_url: 'https://cm.chapote.fr', turnstile_site_key: null,
    apple_client_ids: ['fr.chapote.cm', 'fr.chapote.cm.web'], apple_web_client_id: 'fr.chapote.cm.web',
  }
  assert.equal(appleAppEnabled(cfg, 'fr.chapote.cm'), true)
  assert.equal(appleAppEnabled(cfg, 'fr.chapote.cm.preview'), false)
  assert.equal(appleAppEnabled(cfg, 'host.exp.Exponent'), false)
  assert.equal(appleAppEnabled(cfg, null), false)
  assert.equal(appleAppEnabled(cfg, ''), false)
  assert.equal(appleAppEnabled({ apple_client_ids: [] }, 'fr.chapote.cm'), false)
  assert.equal(appleAppEnabled({ apple_client_ids: null }, 'fr.chapote.cm'), false)
  assert.equal(appleAppEnabled({}, 'fr.chapote.cm'), false)
  assert.equal(appleAppEnabled(null, 'fr.chapote.cm'), false)
  assert.equal(appleAppEnabled(undefined, 'fr.chapote.cm'), false)
})

test('Turnstile de l’inscription : seulement avec une clé publique', () => {
  assert.equal(turnstileSiteKey({ turnstile_site_key: ' 0x4AAA ' }), '0x4AAA')
  assert.equal(turnstileSiteKey({ turnstile_site_key: '  ' }), null)
  assert.equal(turnstileSiteKey({ turnstile_site_key: null }), null)
  assert.equal(turnstileSiteKey(null), null)
  assert.equal(turnstileSiteKey(undefined), null)
})

test('nonce : hexadécimal minuscule, empreinte identique à celle du serveur', () => {
  assert.equal(toHex(new Uint8Array([0, 15, 16, 255])), '000f10ff')
  assert.equal(toHex(new Uint8Array(0)), '')
  assert.equal(toHex(new Uint8Array(32).map((_, i) => i * 7)).length, 64)
  // Le serveur compare à hashlib.sha256(raw.encode()).hexdigest().
  assert.equal(toHex(new Uint8Array(createHash('sha256').update('abc').digest())),
    'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
})

test('nom complet de la première autorisation, tronqué', () => {
  assert.equal(appleFullName(' Ana ', 'Martin'), 'Ana Martin')
  assert.equal(appleFullName('Ana', null), 'Ana')
  assert.equal(appleFullName(null, 'Martin'), 'Martin')
  assert.equal(appleFullName('', '  '), null)
  assert.equal(appleFullName(undefined, undefined), null)
  assert.equal(appleFullName('A'.repeat(100), 'B'.repeat(100))?.length, APPLE_NAME_MAX)
})

test('corps de la requête sans champs vides', () => {
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', 'Ana Martin'), { id_token: 'jwt', nonce: 'n0nce', name: 'Ana Martin' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce'), { id_token: 'jwt', nonce: 'n0nce' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', null, null), { id_token: 'jwt', nonce: 'n0nce' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', '  ', ''), { id_token: 'jwt', nonce: 'n0nce' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', null, 'c0de'), { id_token: 'jwt', nonce: 'n0nce', authorization_code: 'c0de' })
  assert.deepEqual(appleLoginBody('jwt', 'n0nce', 'Ana', 'c0de'),
    { id_token: 'jwt', nonce: 'n0nce', name: 'Ana', authorization_code: 'c0de' })
})

test('annulation : même réponse sur le site et dans l’app', () => {
  assert.equal(appleCancelled({ error: 'popup_closed_by_user' }), true)
  assert.equal(appleCancelled({ error: 'user_cancelled_authorize' }), true)
  assert.equal(appleCancelled({ code: 'ERR_REQUEST_CANCELED' }), true)
  assert.equal(appleCancelled({ code: 'ERR_REQUEST_FAILED' }), false)
  assert.equal(appleCancelled({ error: 'popup_blocked_by_browser' }), false)
  assert.equal(appleCancelled(new Error('réseau')), false)
  assert.equal(appleCancelled('ERR_REQUEST_CANCELED'), false)
  assert.equal(appleCancelled(null), false)
  assert.equal(appleCancelled(undefined), false)
})

test('section « Mot de passe » selon le fournisseur du compte', () => {
  assert.equal(passwordSection('local'), 'form')
  assert.equal(passwordSection('google'), 'google')
  assert.equal(passwordSection('apple'), 'apple')
})

test('fournisseur inconnu ou absent : formulaire, comme un compte local', () => {
  assert.equal(passwordSection('microsoft'), 'form')
  assert.equal(passwordSection(undefined), 'form')
  assert.equal(passwordSection(null), 'form')
})
