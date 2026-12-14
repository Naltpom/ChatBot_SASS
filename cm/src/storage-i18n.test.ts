// Textes du stockage Chapote (shared/cm-core/socle/storage.ts) passés à t() par variable : `npm run i18n:check` ne les voit
// pas.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { STORAGE_TEXTS } from './core/socle/storage.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('textes du stockage (jauge, phrase « sans limite », rotation) : chaque clé a son anglais', () => {
  assert.deepEqual(STORAGE_TEXTS.filter(k => !keys.has(k)), [])
})
