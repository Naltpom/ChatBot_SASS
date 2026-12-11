import { test } from 'node:test'
import assert from 'node:assert/strict'
import { backChoice, composeHasContent, FEEDBACK_EVERY_MS, feedbackDue, type BackState } from './compose-back-logic.ts'

const state = (s: Partial<BackState> = {}): BackState => ({ step: 1, sending: false, hasContent: true, asking: false, done: false, forced: false, ...s })
const empty = { video: null, asset: null, image: null, sound: null, items: [], title: '', caption: '' }

test('étape 2 ou 3 : le retour revient à l’étape d’avant, contenu ou non', () => {
  assert.equal(backChoice(state({ step: 2 })), 'previous')
  assert.equal(backChoice(state({ step: 3 })), 'previous')
  assert.equal(backChoice(state({ step: 2, hasContent: false })), 'previous')
})

test('première étape avec un contenu : la question est posée avant de quitter', () => {
  assert.equal(backChoice(state()), 'ask')
})

test('première étape vide : on quitte sans question', () => {
  assert.equal(backChoice(state({ hasContent: false })), 'leave')
})

test('sortie voulue (publication ou brouillon envoyés) : on quitte sans revenir d’étape ni redemander', () => {
  for (const step of [1, 2, 3] as const) {
    assert.equal(backChoice(state({ step, done: true })), 'leave')
    assert.equal(backChoice(state({ step, done: true, sending: true })), 'leave')
  }
})

test('navigation imposée (connexion, compte bloqué, maintenance) : on part, sans recul d’étape ni question', () => {
  assert.equal(backChoice(state({ forced: true })), 'leave')
  assert.equal(backChoice(state({ forced: true, hasContent: false })), 'leave')
  assert.equal(backChoice(state({ step: 2, forced: true })), 'leave')
  assert.equal(backChoice(state({ step: 3, forced: true })), 'leave')
  assert.equal(backChoice(state({ step: 2, forced: true, sending: true })), 'leave')
})

test('question déjà ouverte : un second retour laisse partir', () => {
  assert.equal(backChoice(state({ asking: true })), 'leave')
})

test('envoi en cours : pas de retour d’étape, la question reste posée si le contenu est là', () => {
  assert.equal(backChoice(state({ step: 2, sending: true })), 'ask')
  assert.equal(backChoice(state({ step: 3, sending: true, hasContent: false })), 'leave')
})

test('contenu : vidéo, élément de bibliothèque, image, son, carrousel, titre ou légende non blancs', () => {
  assert.equal(composeHasContent(empty), false)
  assert.equal(composeHasContent({ ...empty, title: '   ', caption: '\n' }), false)
  assert.equal(composeHasContent({ ...empty, video: { uri: 'file:///v.mp4' } }), true)
  assert.equal(composeHasContent({ ...empty, asset: { id: 1 } }), true)
  assert.equal(composeHasContent({ ...empty, image: { uri: 'file:///i.jpg' } }), true)
  assert.equal(composeHasContent({ ...empty, sound: { uri: 'file:///s.mp3' } }), true)
  assert.equal(composeHasContent({ ...empty, items: [{ uri: 'file:///a.jpg' }] }), true)
  assert.equal(composeHasContent({ ...empty, attachment: { uri: 'file:///d.pdf' } }), true)
  assert.equal(composeHasContent({ ...empty, title: 'Titre' }), true)
  assert.equal(composeHasContent({ ...empty, caption: 'Légende' }), true)
})

test('question au plus une fois par semaine', () => {
  const now = 1_800_000_000_000
  assert.equal(feedbackDue(null, now), true)
  assert.equal(feedbackDue(String(now - FEEDBACK_EVERY_MS + 1), now), false)
  assert.equal(feedbackDue(String(now - 1000), now), false)
  assert.equal(feedbackDue(String(now - FEEDBACK_EVERY_MS), now), true)
  assert.equal(feedbackDue('illisible', now), true)
})
