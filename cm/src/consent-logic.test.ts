import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CONSENT_CLASS, consentWindowAllowed, otherModalOpen } from './consent-logic.ts'

test('fenêtre d\'accord : pages légales sans fenêtre, préfixe /legal/ compris', () => {
  for (const p of ['/privacy', '/terms', '/cgv', '/mentions-legales', '/politique-ia', '/privacy/', '/legal', '/legal/x', '/legal/cgu/2',
    '/en/privacy', '/en/terms', '/en/ai-policy', '/en/legal/tiktok-privacy']) {
    assert.equal(consentWindowAllowed(p, false), false, p)
  }
})

test('fenêtre d\'accord : retours de connexion sans fenêtre', () => {
  for (const p of ['/instagram/callback', '/drive/callback', '/twitch/callback', '/youtube/callback/']) {
    assert.equal(consentWindowAllowed(p, false), false, p)
  }
})

test('fenêtre d\'accord : aucune en maintenance', () => {
  assert.equal(consentWindowAllowed('/', true), false)
  assert.equal(consentWindowAllowed('/connexion', true), false)
})

test('fenêtre d\'accord : partout ailleurs, connexion, inscription, liste d\'attente et parcours compris', () => {
  for (const p of ['/', '/connexion', '/inscription', '/mot-de-passe-oublie', '/planning', '/parcours/classique', '/avis', '/fonctionnalites', '/admin/legal', '/legalite']) {
    assert.equal(consentWindowAllowed(p, false), true, p)
  }
})

const dialog = (hasConsent: boolean) => ({
  querySelector: (s: string) => (hasConsent && s === `:scope > .${CONSENT_CLASS}` ? {} : null),
})

test('autre fenêtre ouverte : la feuille d\'accord ne compte pas', () => {
  assert.equal(otherModalOpen([]), false)
  assert.equal(otherModalOpen([dialog(true)]), false)
  assert.equal(otherModalOpen([dialog(false)]), true)
  assert.equal(otherModalOpen([dialog(true), dialog(false)]), true)
})
