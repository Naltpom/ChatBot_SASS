// Traductions des textes de core/apps/content/composer/post-kinds.ts (libellés, descriptions, notes, modèles de phrase), passés à t() par
// variable : `npm run i18n:check` ne les voit pas.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { POST_KINDS_TEXTS } from './core/apps/content/composer/post-kinds.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque texte de core/apps/content/composer/post-kinds.ts a sa traduction anglaise', () => {
  assert.ok(POST_KINDS_TEXTS.length > 0)
  assert.deepEqual(POST_KINDS_TEXTS.filter(s => !keys.has(s)), [])
})
