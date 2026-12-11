import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { PLATFORM_IDS, platformDef } from '../core/platforms.ts'
import { FAQ } from './faq.ts'
import { networkStates } from './plateformes-logic.ts'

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

// Le JSON-LD FAQPage du pré-rendu (scripts/prerender.mjs) lit l'export FAQ de prerender.tsx, et l'accueil affiche
// t(question) et t(réponse) de la même liste : un seul texte, déclaré et affiché mot pour mot.
test('le pré-rendu et l’accueil lisent la même liste', () => {
  assert.match(src('../prerender.tsx'), /^export \{ FAQ \} from '\.\/landing\/faq'$/m)
  const landing = src('../pages/Landing.tsx')
  assert.match(landing, /^import \{ FAQ \} from '\.\.\/landing\/faq'$/m)
  assert.match(landing, /FAQ\.map\(\(\[q, a\]/)
  assert.match(landing, /\{t\(q\)\}/)
  assert.match(landing, /\{t\(a\)\}/)
})

// Réponse écrite pour les états du jour : si une validation change un état, ce test rappelle de la réécrire.
test('la réponse sur les réseaux décrit les états du jour de plateformes-logic', () => {
  const answer = FAQ.find(([q]) => q.startsWith('Quels réseaux'))?.[1] ?? ''
  for (const p of PLATFORM_IDS) assert.ok(answer.includes(platformDef(p).label), p)
  assert.deepEqual(networkStates().map(s => [s.platform, s.access]), [
    ['tiktok', 'limite'], ['youtube', 'oui'], ['instagram', 'bientot'], ['threads', 'bientot'], ['facebook', 'bientot'],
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
