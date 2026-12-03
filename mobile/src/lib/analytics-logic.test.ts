import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cleanPath, connectedSince, isApiFailure, makeThrottle, screenName, shortReason } from './analytics-logic.ts'

test('chemin d’API : ni requête, ni identifiant, ni adresse du serveur', () => {
  assert.equal(cleanPath('/api/cm/comments/12/reply?org_id=3'), '/api/cm/comments/:id/reply')
  assert.equal(cleanPath('/api/cm/inbox/keyword?word=secret'), '/api/cm/inbox/keyword')
  assert.equal(cleanPath('https://cm.chapote.fr/api/cm/posts/987/schedule'), '/api/cm/posts/:id/schedule')
  assert.equal(cleanPath('/api/cm/accounts/instagram/42/sync'), '/api/cm/accounts/instagram/:id/sync')
  assert.equal(cleanPath('/api/cm/inbox/conversations/aWdfZAG9uZAToxNzg0/send'), '/api/cm/inbox/conversations/:id/send')
  assert.equal(cleanPath('/api/cm/inbox/conversations/t_10%3A2/send'), '/api/cm/inbox/conversations/:id/send')
  assert.equal(cleanPath('/api/cm/x/123e4567-e89b-12d3-a456-426614174000'), '/api/cm/x/:id')
  assert.equal(cleanPath('/api/auth/2fa/login/totp'), '/api/auth/2fa/login/totp')
  assert.equal(cleanPath('/api/cm/inbox/keyword-rules'), '/api/cm/inbox/keyword-rules')
  assert.equal(cleanPath(''), '/')
})

test('nom d’écran : groupes et index retirés, segments dynamiques en :id', () => {
  assert.equal(screenName(['(tabs)']), '/')
  assert.equal(screenName(['(tabs)', 'index']), '/')
  assert.equal(screenName(['(tabs)', 'comments']), '/comments')
  assert.equal(screenName(['post', '[id]']), '/post/:id')
  assert.equal(screenName(['account-sheet', '[key]']), '/account-sheet/:id')
  assert.equal(screenName(['settings', 'index']), '/settings')
  assert.equal(screenName([]), '/')
})

test('raison courte : code de l’API, sinon statut, sinon réseau', () => {
  assert.equal(shortReason({ status: 409, data: { code: 'account_taken' } }), 'account_taken')
  assert.equal(shortReason({ status: 502 }), 'http_502')
  assert.equal(shortReason({ status: 0 }), 'reseau')
  assert.equal(shortReason({ status: 400, data: { code: 'un texte avec des espaces' } }), 'http_400')
  assert.equal(shortReason(new Error('x')), 'inconnue')
  assert.equal(shortReason(null), 'inconnue')
})

test('erreur d’API comptée : 5xx et réseau seulement', () => {
  assert.equal(isApiFailure(0), true)
  assert.equal(isApiFailure(500), true)
  assert.equal(isApiFailure(503), true)
  assert.equal(isApiFailure(404), false)
  assert.equal(isApiFailure(401), false)
})

test('limite : une même clé une fois par fenêtre', () => {
  const ok = makeThrottle(60_000)
  assert.equal(ok('a', 0), true)
  assert.equal(ok('a', 30_000), false)
  assert.equal(ok('b', 30_000), true)
  assert.equal(ok('a', 61_000), true)
})

test('compte connecté depuis le début de la connexion (marge d’horloge)', () => {
  const start = Date.parse('2026-12-03T10:00:00Z')
  assert.equal(connectedSince('2026-12-03T10:01:00Z', start), true)
  assert.equal(connectedSince('2026-12-03T09:57:00Z', start), true)
  assert.equal(connectedSince('2026-12-03T09:00:00Z', start), false)
  assert.equal(connectedSince(null, start), false)
  assert.equal(connectedSince('pas une date', start), false)
})
