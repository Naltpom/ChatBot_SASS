import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { WELCOME_STEPS } from '../lib/onboarding.ts'
import { BETA_STEPS, landingSteps } from './steps-logic.ts'
import { englishKeys } from '../lib/i18n/english-keys.mjs'

test('app ouverte : les étapes de /bienvenue seules, dans leur ordre', () => {
  const steps = landingSteps(false)
  assert.equal(steps.length, WELCOME_STEPS.length)
  assert.deepEqual(steps.map(s => s.title), ['Tes informations', 'Tes comptes', 'Première vidéo'])
})

test('/bienvenue et /inscription affichent les mêmes mots que l’accueil', () => {
  assert.deepEqual([...WELCOME_STEPS], landingSteps(false).map(s => s.title))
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
  const keys = englishKeys()
  const texts = landingSteps(true).flatMap(s => [s.title, s.text])
  assert.deepEqual(texts.filter(s => !keys.has(s)), [])
})

// Inscription, connexion, premiers pas, parcours d'inscription et avis tutoient comme l'accueil. Toutes les chaînes
// entre apostrophes droites hors commentaires : celles passées à t() par une variable (étapes, puces) comptent aussi.
test('les écrans de connexion et de premiers pas tutoient', () => {
  const screens = [
    '../apps/accueil/auth/Welcome.tsx', '../apps/accueil/auth/AuthLayout.tsx', '../apps/accueil/auth/Login.tsx', '../apps/accueil/auth/Register.tsx',
    '../apps/accueil/auth/Forgot.tsx', '../apps/espace/settings/TwoFactor.tsx', '../apps/accueil/auth/ConfirmEmail.tsx', '../ui/fields.tsx',
    '../apps/accueil/waitlist/Waitlist.tsx', '../shell/TooYoung.tsx', '../apps/espace/settings/AppleButton.tsx', '../apps/espace/settings/GoogleButton.tsx',
    '../pages/Contact.tsx', '../apps/accueil/parcours/shared.tsx', '../apps/accueil/parcours/Classic.tsx',
    '../apps/accueil/parcours/Schedule.tsx', '../apps/accueil/parcours/Discussion.tsx',
  ]
  const comment = /(?<=^|[\s{])\/\*[\s\S]*?\*\/|(?<=^|\s)\/\/.*$/gm
  const literal = /'((?:\\.|[^'\\\n])*)'/g
  const formal = /\b(vous|votre|vos)\b|\b(?!chez\b|assez\b)\p{L}+ez\b/iu
  for (const f of screens) {
    const code = readFileSync(new URL(f, import.meta.url), 'utf8').replaceAll(comment, '')
    const texts = [...code.matchAll(literal)].map(m => m[1])
    assert.ok(texts.length > 0, f)
    assert.deepEqual(texts.filter(x => formal.test(x)), [], f)
  }
})
