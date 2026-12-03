import { test } from 'node:test'
import assert from 'node:assert/strict'
import { callbackPage } from './oauth-return-logic.ts'

test('web : jamais l’adresse du lien, toujours le retour de cm.chapote.fr', () => {
  assert.equal(callbackPage('tiktok', 'https://evil.example', true), 'https://cm.chapote.fr/tiktok/callback')
  assert.equal(callbackPage('youtube', 'https://chapote.fr/youtube/callback', true), 'https://cm.chapote.fr/youtube/callback')
  assert.equal(callbackPage('drive', undefined, true), 'https://cm.chapote.fr/drive/callback')
})

test('natif : adresse de chapote.fr gardée, toute autre remplacée', () => {
  assert.equal(callbackPage('tiktok', 'https://chapote.fr/tiktok/callback', false), 'https://chapote.fr/tiktok/callback')
  assert.equal(callbackPage('tiktok', 'https://cm.chapote.fr/tiktok/callback', false), 'https://cm.chapote.fr/tiktok/callback')
  for (const bad of ['https://evil.example/x', 'https://chapote.fr.evil.example/', 'javascript:alert(1)', 'http://chapote.fr/x', 'https://cm.chapote.fr/x?u=1', ''])
    assert.equal(callbackPage('tiktok', bad, false), 'https://cm.chapote.fr/tiktok/callback', bad)
})

test('plateforme inconnue : rien à ouvrir', () => {
  assert.equal(callbackPage('evil.example/x', undefined, true), null)
  assert.equal(callbackPage('', 'https://chapote.fr/x', false), null)
})
