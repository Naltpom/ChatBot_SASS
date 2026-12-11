import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { PLATFORM_IDS, platformDef } from '../core/platforms.ts'
import { FAQ } from './faq.ts'
import { betaNetworkStates } from './plateformes-logic.ts'

const src = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('texte brut : ni variable, ni balise, ni retour à la ligne, que t() en français rend tel quel', () => {
  assert.ok(FAQ.length >= 6)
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

// Le JSON-LD FAQPage du pré-rendu (scripts/prerender.mjs) lit l'export FAQ de prerender.tsx, et l'accueil « / » affiche
// t(question) et t(réponse) de la même liste : un seul texte, déclaré et affiché mot pour mot.
test('le pré-rendu et l’accueil lisent la même liste', () => {
  assert.match(src('../prerender.tsx'), /^export \{ FAQ_ACCUEIL as FAQ \} from '\.\/landing\/accueil\/accueil-logic'$/m)
  assert.match(src('../prerender.tsx'), /'\/': \{ el: \(\) => <Accueil \/>/)
  const questions = src('./accueil/Questions.tsx')
  assert.match(questions, /^import \{ FAQ_ACCUEIL \} from '\.\/accueil-logic\.ts'$/m)
  assert.match(questions, /FAQ_ACCUEIL\.map\(\(\[q, r\]/)
  assert.match(questions, /\{t\(q\)\}/)
  assert.match(questions, /\{t\(r\)\}/)
})

// Réponse écrite pour la vue bêta : si un état change, ce test rappelle de la réécrire.
test('la réponse sur les réseaux décrit la vue bêta de plateformes-logic', () => {
  const answer = FAQ.find(([q]) => q.startsWith('Quels réseaux'))?.[1] ?? ''
  for (const p of PLATFORM_IDS) assert.ok(answer.includes(platformDef(p).label), p)
  assert.doesNotMatch(answer, /bientôt|validation|audit|dès que/i)
  assert.deepEqual(betaNetworkStates().map(s => [s.platform, s.access]), [
    ['tiktok', 'limite'], ['youtube', 'oui'], ['instagram', 'oui'], ['threads', 'oui'], ['facebook', 'oui'],
    ['podcast', 'oui'], ['linkedin', 'limite'],
  ])
})

// Textes passés à t() par variable : `npm run i18n:check` ne les voit pas. Même lecture des clés que lui.
test('chaque question et chaque réponse a sa traduction anglaise', () => {
  const dir = new URL('../i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  assert.deepEqual(FAQ.flat().filter(s => !keys.has(s)), [])
})
