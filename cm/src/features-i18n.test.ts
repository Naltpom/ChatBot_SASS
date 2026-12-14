// Traductions des textes de core/apps/accueil/landing/features.ts (pages /fonctionnalites et /admin/fonctionnalites). Ces textes sont
// passés à t() par variable : `npm run i18n:check` ne les voit pas, ce test les vérifie dans les dictionnaires anglais.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { textes } from './core/apps/accueil/landing/features.ts'

// Même lecture des clés que scripts/i18n-check.mjs.
const dir = new URL('./lib/i18n/en/', import.meta.url).pathname
const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
const keys = new Set<string>()
for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))

test('chaque texte du tableau des fonctionnalités a sa traduction anglaise', () => {
  const manquants = textes().filter(s => !keys.has(s))
  assert.deepEqual(manquants, [])
})
