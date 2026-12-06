import { test } from 'node:test'
import assert from 'node:assert/strict'
import { deletionErrorView } from './account-delete-logic.ts'

const t = (key: string, params?: Record<string, string | number>) =>
  key.replaceAll(/\{(\w+)\}/g, (_, k: string) => String(params?.[k] ?? `{${k}}`))
const apiError = (status: number, message: string, data?: Record<string, unknown>) => Object.assign(new Error(message), { status, data })

test('serveur injoignable, route inconnue ou panne : repli par e-mail vers rgpd@chapote.fr, depuis l’adresse du compte', () => {
  for (const status of [0, 404, 405, 503]) {
    const v = deletionErrorView(apiError(status, 'Erreur'), 'lea@example.com', t)
    assert.equal(v.kind, 'mailto')
    assert.equal(v.text, 'Écrivez à rgpd@chapote.fr depuis lea@example.com.')
    assert.ok(v.kind === 'mailto' && v.href.startsWith('mailto:rgpd@chapote.fr?'))
    assert.ok(v.kind === 'mailto' && v.href.includes(encodeURIComponent('lea@example.com')))
  }
})

test('erreur sans statut : le client HTTP de l’app lève une ApiError de statut 0 quand le réseau manque, une autre erreur s’affiche telle quelle', () => {
  assert.deepEqual(deletionErrorView(new Error('Stockage indisponible'), 'lea@example.com', t), { kind: 'message', text: 'Stockage indisponible' })
})

test('refus du serveur : son message, sans repli par e-mail', () => {
  assert.deepEqual(deletionErrorView(apiError(403, 'Mot de passe incorrect.', { code: 'reauth_failed', message: 'Mot de passe incorrect.' }), 'a@b.c', t),
    { kind: 'message', text: 'Mot de passe incorrect.' })
  assert.deepEqual(deletionErrorView(apiError(409, 'Abonnement en cours.', { code: 'subscription_active' }), 'a@b.c', t),
    { kind: 'message', text: 'Abonnement en cours.' })
  assert.deepEqual(deletionErrorView(apiError(429, ''), 'a@b.c', t), { kind: 'message', text: 'Erreur' })
})

test('second facteur exigé : une phrase lisible, jamais le code twofa_session_required', () => {
  const v = deletionErrorView(apiError(403, 'twofa_session_required'), 'a@b.c', t)
  assert.equal(v.kind, 'message')
  assert.ok(!v.text.includes('twofa_session_required'))
  assert.ok(v.text.includes('cm.chapote.fr'))
})
