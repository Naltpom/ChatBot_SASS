import { test } from 'node:test'
import assert from 'node:assert/strict'
import { callbackPage } from './oauth-return-logic.ts'

test('web : jamais l’adresse du lien, toujours le retour de cm.chapote.fr', () => {
  assert.equal(callbackPage('tiktok', 'https://evil.example', true), 'https://cm.chapote.fr/tiktok/callback')
  assert.equal(callbackPage('youtube', 'https://chapote.fr/youtube/callback', true), 'https://cm.chapote.fr/youtube/callback')
  assert.equal(callbackPage('drive', undefined, true), 'https://cm.chapote.fr/drive/callback')
})

test('natif : adresse de chapote.fr gardée', () => {
  assert.equal(callbackPage('tiktok', 'https://chapote.fr/tiktok/callback', false), 'https://chapote.fr/tiktok/callback')
  assert.equal(callbackPage('tiktok', 'https://cm.chapote.fr/tiktok/callback', false), 'https://cm.chapote.fr/tiktok/callback')
})

test('natif : toute autre adresse remplacée par le retour de cm.chapote.fr', () => {
  const bad = ['https://evil.example/x', 'https://chapote.fr.evil.example/', 'javascript:alert(1)', 'http://chapote.fr/x',
    'https://cm.chapote.fr/x?u=1', 'https://chapote.fr/tiktok/callback#https://evil.example', '', undefined]
  for (const url of bad)
    assert.equal(callbackPage('tiktok', url, false), 'https://cm.chapote.fr/tiktok/callback', String(url))
})

test('plateforme inconnue : rien à ouvrir, sur le web comme en natif', () => {
  for (const web of [true, false]) {
    assert.equal(callbackPage('evil.example/x', undefined, web), null)
    assert.equal(callbackPage('evil.example/x', 'https://chapote.fr/x', web), null)
    assert.equal(callbackPage('', 'https://chapote.fr/x', web), null)
    assert.equal(callbackPage('', undefined, web), null)
  }
})
