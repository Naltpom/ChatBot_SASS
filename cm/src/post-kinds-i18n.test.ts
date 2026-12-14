// Traductions des textes de core/apps/content/composer/post-kinds.ts (libellés, descriptions, notes, modèles de phrase), passés à t() par
// variable : `npm run i18n:check` ne les voit pas.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { POST_KINDS_TEXTS } from './core/apps/content/composer/post-kinds.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('chaque texte de core/apps/content/composer/post-kinds.ts a sa traduction anglaise', () => {
  assert.ok(POST_KINDS_TEXTS.length > 0)
  assert.deepEqual(POST_KINDS_TEXTS.filter(s => !keys.has(s)), [])
})
