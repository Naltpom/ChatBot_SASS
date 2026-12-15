import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { KEYWORD_TEXTS } from '../../../core/socle/keyword-targets.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('textes communs des mots-clés : tous traduits en anglais', () => {
  assert.deepEqual(KEYWORD_TEXTS.filter(k => !keys.has(k)), [])
})
