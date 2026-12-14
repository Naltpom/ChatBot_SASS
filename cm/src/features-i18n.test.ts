// Traductions des textes de core/apps/accueil/landing/features.ts (pages /fonctionnalites et /admin/fonctionnalites). Ces textes sont
// passés à t() par variable : `npm run i18n:check` ne les voit pas, ce test les vérifie dans les dictionnaires anglais.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { textes } from './core/apps/accueil/landing/features.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('chaque texte du tableau des fonctionnalités a sa traduction anglaise', () => {
  const manquants = textes().filter(s => !keys.has(s))
  assert.deepEqual(manquants, [])
})
