// Menu des cartes du planning, côté site : identité d'une carte d'un jour à l'autre. Complète planning-menu.test.ts
// (DELETE avec les cibles confirmées et nature d'une carte venue d'une vidéo relevée : core/planning-actions.test.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { cardKey } from './planning-menu.ts'

test('carte : une même publication sur deux jours donne deux cartes distinctes', () => {
  const monday = { key: 'p123', at: '2026-12-07T09:00:00Z' }
  const tuesday = { key: 'p123', at: '2026-12-08T18:30:00Z' }
  assert.notEqual(cardKey(monday), cardKey(tuesday))
  assert.equal(cardKey(monday), cardKey({ ...monday }))
})
