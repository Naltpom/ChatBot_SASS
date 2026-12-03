// FICHIER COPIÉ depuis shared/cm-core/security.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { appLabel, b64urlToBytes, b64urlToBytesStrict, bytesToB64url, codeReady, needsStepUp, recoveryFirst, shownCount, totpCode } from './security.ts'

test('où une connexion a été ouverte', () => {
  assert.equal(appLabel('cm-mobile', 'mobile'), 'Application Chapote CM')
  assert.equal(appLabel(null, 'mobile'), 'Application Chapote CM')
  assert.equal(appLabel('cm-mobile', 'web'), 'Application Chapote CM')
  assert.equal(appLabel('cm', 'web'), 'Site Chapote CM')
  assert.equal(appLabel('chapote', 'web'), 'chapote.fr')
  assert.equal(appLabel('music', 'web'), 'music.chapote.fr')
  assert.equal(appLabel('inconnu', 'web'), '')
})

test('liste d’appareils : tout jusqu’à 6, sinon 5 et « Afficher les autres »', () => {
  assert.equal(shownCount(3, false), 3)
  assert.equal(shownCount(6, false), 6)
  assert.equal(shownCount(7, false), 5)
  assert.equal(shownCount(40, true), 40)
})

test('connexion dans l’app : code de secours d’office sans application d’authentification', () => {
  assert.equal(recoveryFirst({ totp: false, recovery: true }), true)
  assert.equal(recoveryFirst({ totp: true, recovery: true }), false)
  assert.equal(recoveryFirst({ totp: false, recovery: false }), false)
})

test('re-vérification demandée par l’API', () => {
  assert.equal(needsStepUp({ status: 403, message: 'twofa_session_required' }), true)
  assert.equal(needsStepUp({ status: 403, message: 'Accès refusé' }), false)
  assert.equal(needsStepUp({ status: 401, message: 'twofa_session_required' }), false)
  assert.equal(needsStepUp(new Error('x')), false)
  assert.equal(needsStepUp(null), false)
})

test('code tapé : espaces retirés, 6 caractères au moins pour l’envoyer', () => {
  assert.equal(totpCode(' 123 456 '), '123456')
  assert.equal(codeReady('123 45'), false)
  assert.equal(codeReady('123 456'), true)
  assert.equal(codeReady('abcd-efgh'), true)                     // code de secours
  assert.equal(codeReady(''), false)
})

test('base64url : identique à Node pour chaque longueur, aller-retour', () => {
  for (let n = 0; n < 70; n++) {
    const bytes = new Uint8Array(Array.from({ length: n }, (_, i) => (i * 37 + n) % 256))
    const enc = bytesToB64url(bytes)
    assert.equal(enc, Buffer.from(bytes).toString('base64url'))
    assert.deepEqual(Array.from(b64urlToBytes(enc)), Array.from(bytes))
  }
  const bytes = new Uint8Array([0, 255, 250, 62, 63, 1])
  assert.equal(bytesToB64url(bytes), 'AP_6Pj8B')
  assert.deepEqual(Array.from(b64urlToBytes('AP_6Pj8B')), Array.from(bytes))
  assert.deepEqual(Array.from(b64urlToBytes('YQ')), [97])
  // base64 classique avec « = » (relu aussi), caractères étrangers ignorés.
  assert.deepEqual(Array.from(b64urlToBytes('AP/6Pj8B')), Array.from(bytes))
  assert.deepEqual(Array.from(b64urlToBytes('YQ==')), [97])
  assert.equal(String.fromCharCode(...b64urlToBytes('eyJzdWIiOjEyfQ')), '{"sub":12}')
})

test('base64url strict (site) : mêmes octets, exception sur une valeur abîmée comme atob', () => {
  assert.deepEqual(Array.from(b64urlToBytesStrict('AP_6Pj8B')), [0, 255, 250, 62, 63, 1])
  assert.deepEqual(Array.from(b64urlToBytesStrict('AP/6Pj8B')), [0, 255, 250, 62, 63, 1])
  assert.deepEqual(Array.from(b64urlToBytesStrict('YQ')), [97])
  assert.deepEqual(Array.from(b64urlToBytesStrict('YQ==')), [97])
  assert.deepEqual(Array.from(b64urlToBytesStrict('')), [])
  for (const bad of ['YQ!', 'Y Q', 'A', 'AAAAA', 'YQ===', '=YQ', 'Y=Q']) assert.throws(() => b64urlToBytesStrict(bad), /base64url invalide/, bad)
})

test('PKCE : défi = base64url(sha256(vérificateur)) sur 43 caractères', () => {
  const verifier = bytesToB64url(new Uint8Array(48).fill(7))
  const challenge = bytesToB64url(new Uint8Array(createHash('sha256').update(verifier).digest()))
  assert.equal(challenge.length, 43)
  assert.match(challenge, /^[A-Za-z0-9_-]{43}$/)
})
