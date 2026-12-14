// Textes du stockage Chapote (shared/cm-core/socle/storage.ts) passés à t() par variable : `npm run i18n:check` ne les voit
// pas.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { STORAGE_TEXTS } from './core/socle/storage.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('textes du stockage (jauge, phrase « sans limite », rotation) : chaque clé a son anglais', () => {
  assert.deepEqual(STORAGE_TEXTS.filter(k => !keys.has(k)), [])
})
