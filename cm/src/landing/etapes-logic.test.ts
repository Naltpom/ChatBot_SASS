import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { WELCOME_STEPS } from '../onboarding.ts'
import { BETA_STEPS, landingSteps } from './etapes-logic.ts'

test('app ouverte : les étapes de /bienvenue seules, dans leur ordre', () => {
  const steps = landingSteps(false)
  assert.equal(steps.length, WELCOME_STEPS.length)
  assert.deepEqual(steps.map(s => s.title), ['Tes informations', 'Tes comptes', 'Première vidéo'])
})

test('bêta privée : inscription, ticket et ouverture, puis les étapes de /bienvenue', () => {
  const steps = landingSteps(true)
  assert.equal(steps.length, BETA_STEPS.length + WELCOME_STEPS.length)
  assert.deepEqual(steps.map(s => s.title), [
    'Inscris-toi', 'Reçois ton ticket', 'Ouverture', 'Tes informations', 'Tes comptes', 'Première vidéo',
  ])
  assert.deepEqual(steps.slice(BETA_STEPS.length), landingSteps(false))
})

test('chaque étape a un titre et un texte, au tutoiement', () => {
  for (const s of landingSteps(true)) {
    assert.ok(s.title && s.text, s.title)
    assert.doesNotMatch(`${s.title} ${s.text}`, /\b(vous|vos|votre)\b/i, s.title)
  }
})

// Textes passés à t() par variable : `npm run i18n:check` ne les voit pas. Même lecture des clés que lui.
test('chaque texte a sa traduction anglaise', () => {
  const dir = new URL('../i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  const texts = landingSteps(true).flatMap(s => [s.title, s.text])
  assert.deepEqual(texts.filter(s => !keys.has(s)), [])
})
