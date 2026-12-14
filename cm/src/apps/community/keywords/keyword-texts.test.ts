import { test } from 'node:test'
import assert from 'node:assert/strict'
import { KEYWORD_TEXTS } from '../../../core/socle/keyword-targets.ts'
import { englishKeys } from '../../../lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('textes communs des mots-clés : tous traduits en anglais', () => {
  assert.deepEqual(KEYWORD_TEXTS.filter(k => !keys.has(k)), [])
})
