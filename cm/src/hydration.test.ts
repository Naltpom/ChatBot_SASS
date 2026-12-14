import { test } from 'node:test'
import assert from 'node:assert/strict'
import { canHydrate, legalFileAt, prerenderLang } from './hydration.ts'

test('prerenderLang : anglais sous /en, français ailleurs', () => {
  assert.equal(prerenderLang('/en'), 'en')
  assert.equal(prerenderLang('/en/guides/schedule-tiktok-videos'), 'en')
  assert.equal(prerenderLang('/'), 'fr')
  assert.equal(prerenderLang('/privacy'), 'fr')
})

test('canHydrate : même page, même langue, sans paramètre qui change la page', () => {
  assert.equal(canHydrate('/', '/', '', 'fr'), true)
  assert.equal(canHydrate('/', '/', '', 'en'), false, 'accueil dans un navigateur anglais')
  assert.equal(canHydrate('/en', '/en/', '', 'en'), true)
  assert.equal(canHydrate('/privacy', '/privacy', '?utm_source=x&fbclid=1', 'fr'), true)
  assert.equal(canHydrate('/privacy', '/privacy', '?version=3', 'fr'), false)
  assert.equal(canHydrate('/privacy', '/privacy', '?lang=en', 'fr'), false)
  assert.equal(canHydrate('/privacy', '/terms', '', 'fr'), false)
  assert.equal(canHydrate(null, '/', '', 'fr'), false)
})

test('legalFileAt : texte légal de chaque page légale, dans la langue affichée', () => {
  assert.equal(legalFileAt('/privacy', 'fr'), 'privacy.md')
  assert.equal(legalFileAt('/privacy', 'en'), 'privacy.en.md')
  assert.equal(legalFileAt('/en/terms', 'en'), 'terms.en.md')
  assert.equal(legalFileAt('/legal/tiktok-confidentialite', 'fr'), 'platforms/tiktok.md')
  assert.equal(legalFileAt('/en/legal/tiktok-privacy', 'en'), 'platforms/tiktok.en.md')
  assert.equal(legalFileAt('/legal/inconnue', 'fr'), null)
  assert.equal(legalFileAt('/guides', 'fr'), null)
})
