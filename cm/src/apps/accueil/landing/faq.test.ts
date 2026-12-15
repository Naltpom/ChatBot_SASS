import { test } from 'node:test'
import assert from 'node:assert/strict'
import { PLATFORM_IDS, platformDef } from '../../../core/socle/platforms.ts'
import { FAQ } from './faq.ts'
import { betaNetworkStates } from './platforms-logic.ts'
import { englishKeys } from '../../../lib/i18n/english-keys.mjs'

test('texte brut : ni variable, ni balise, ni retour à la ligne, que t() en français rend tel quel', () => {
  assert.ok(FAQ.length >= 5)
  for (const [q, a] of FAQ) {
    assert.ok(q.endsWith('?'), q)
    assert.ok(a.length > 0, q)
    assert.doesNotMatch(`${q} ${a}`, /[{}<>\n]/, q)
  }
  assert.equal(new Set(FAQ.map(([q]) => q)).size, FAQ.length)
})

test('tutoiement', () => {
  for (const [q, a] of FAQ) assert.doesNotMatch(`${q} ${a}`, /\b(vous|vos|votre)\b/i, q)
})

// Réponse écrite pour la vue bêta : si un état change, ce test rappelle de la réécrire.
test('la réponse sur les réseaux décrit la vue bêta de plateformes-logic', () => {
  const answer = FAQ.find(([q]) => q.startsWith('Quels réseaux'))?.[1] ?? ''
  for (const p of PLATFORM_IDS) assert.ok(answer.includes(platformDef(p).label), p)
  // La page publique ne détaille ni l'audit de TikTok ni la validation de Meta : la page Fonctionnalités et l'app le font.
  assert.doesNotMatch(answer, /bientôt|audit|dès que|brouillon|validation|testeur/i)
  assert.match(answer, /Instagram, Threads et Facebook : tes publications partent à l’heure choisie\./)
  assert.deepEqual(betaNetworkStates().map(s => [s.platform, s.access]), [
    ['tiktok', 'limite'], ['youtube', 'oui'], ['instagram', 'oui'], ['threads', 'oui'], ['facebook', 'oui'],
    ['podcast', 'oui'], ['linkedin', 'limite'],
  ])
})

// Textes passés à t() par variable : `npm run i18n:check` ne les voit pas. Même lecture des clés que lui.
test('chaque question et chaque réponse a sa traduction anglaise', () => {
  const keys = englishKeys()
  assert.deepEqual(FAQ.flat().filter(s => !keys.has(s)), [])
})
