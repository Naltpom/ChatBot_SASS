import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DEMOS, demoActive, etatDemo, libelleProgramme, texteTape } from './fonctions-logic.ts'

test('demoActive : le repère le plus visible', () => {
  assert.equal(demoActive([0, 0.3, 0.1, 0], 0), 1)
  assert.equal(demoActive([0, 0.1, 0.4, 0], 1), 2)
})

test('demoActive : à égalité, la précédente si elle en est, sinon la première', () => {
  assert.equal(demoActive([0, 0.2, 0.2, 0], 2), 2)
  assert.equal(demoActive([0, 0.2, 0.2, 0], 1), 1)
  assert.equal(demoActive([0.2, 0, 0.2, 0], 3), 0)
})

test('demoActive : aucun repère visible, la précédente', () => {
  assert.equal(demoActive([0, 0, 0, 0], 2), 2)
  assert.equal(demoActive([], 0), 0)
})

test('demoActive : bornes 0 et 3', () => {
  assert.equal(demoActive([0.4, 0, 0, 0], 2), 0)
  assert.equal(demoActive([0, 0, 0, 0.4], 0), 3)
  assert.equal(demoActive([0, 0, 0, 0], 7), 3)
})

test('demoActive : aucune démo (-1) tant qu’aucun repère n’a été visible', () => {
  assert.equal(demoActive([0, 0, 0, 0], -1), -1)
  assert.equal(demoActive([], -1), -1)
  assert.equal(demoActive([0.3, 0, 0, 0], -1), 0)
  assert.equal(demoActive([0, 0.2, 0.4, 0], -1), 2)
})

test('etatDemo : passées en fin, active qui joue, suivantes au repos', () => {
  assert.deepEqual(DEMOS.map((_, i) => etatDemo(i, -1)), ['repos', 'repos', 'repos', 'repos'])
  assert.deepEqual(DEMOS.map((_, i) => etatDemo(i, 1)), ['fin', 'joue', 'repos', 'repos'])
  assert.deepEqual(DEMOS.map((_, i) => etatDemo(i, 0)), ['joue', 'repos', 'repos', 'repos'])
  assert.deepEqual(DEMOS.map((_, i) => etatDemo(i, 3)), ['fin', 'fin', 'fin', 'joue'])
})

test('libelleProgramme : jour court et heure sur 24 h', () => {
  const d = new Date(2026, 11, 10, 18, 23)
  assert.equal(libelleProgramme(d, 'fr'), 'jeu. 18:23')
  assert.equal(libelleProgramme(d, 'fr-FR'), 'jeu. 18:23')
  assert.equal(libelleProgramme(d, 'en'), 'Thu 18:23')
  assert.equal(libelleProgramme(d, 'en-US'), 'Thu 18:23')
})

test('texteTape : rien à 0, le début en cours, tout le texte au-delà de la fin', () => {
  assert.equal(texteTape('Merci !', 0, 50), '')
  assert.equal(texteTape('Merci !', -200, 50), '')
  assert.equal(texteTape('Merci !', 149, 50), 'Me')
  assert.equal(texteTape('Merci !', 150, 50), 'Mer')
  assert.equal(texteTape('Merci !', 10_000, 50), 'Merci !')
  assert.equal(texteTape('Été 𝄞', 200, 50), 'Été ')
  assert.equal(texteTape('Été 𝄞', 250, 50), 'Été 𝄞')
})
