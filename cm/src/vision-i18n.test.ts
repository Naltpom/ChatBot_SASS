// Traductions des textes de « Notre vision » passés à t() par variable (`npm run i18n:check` ne les voit pas) :
// libellés des états (core/apps/accueil/landing/vision.ts), titres de la rubrique (pages/admin/shared.tsx, nav.ts, shell.tsx).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { VISION_STATUT_LABEL } from './core/apps/accueil/landing/vision.ts'
import { englishKeys } from './lib/i18n/english-keys.mjs'

// Même lecture des clés que scripts/i18n-check.mjs.
const keys = englishKeys()

test('chaque libellé d’état de la feuille de route a sa traduction anglaise', () => {
  const manquants = Object.values(VISION_STATUT_LABEL).filter(s => !keys.has(s))
  assert.deepEqual(manquants, [])
})

test('la rubrique « Notre vision » de l’administration est traduite', () => {
  for (const s of ['Notre vision', 'Notre vision : réseaux à venir', 'Vision']) assert.ok(keys.has(s), s)
})
