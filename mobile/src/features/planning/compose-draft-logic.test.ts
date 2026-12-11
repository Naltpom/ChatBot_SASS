import { test } from 'node:test'
import assert from 'node:assert/strict'
import { DRAFT_MAX_AGE_MS, draftKeyOf, draftStep, draftUsable, type ComposeDraft } from './compose-draft-logic.ts'

const NOW = 1_800_000_000_000
const video = { uri: 'file:///v.mp4', name: 'v.mp4', size: 10, duration: 3, mime: 'video/mp4' }
const draft = (d: Partial<ComposeDraft> = {}): ComposeDraft => ({
  title: '', caption: '', picked: [], when: 'at', at: new Date(NOW).toISOString(), sameTime: true, video: null, rights: '', rightsNote: '', savedAt: NOW, ...d,
})

test('clé du brouillon : une par personne, 0 sans session', () => {
  assert.equal(draftKeyOf(12), 'cm.draft.new.12')
  assert.equal(draftKeyOf(undefined), 'cm.draft.new.0')
})

test('brouillon vide : rien à reprendre', () => {
  assert.equal(draftUsable(draft(), NOW), false)
  assert.equal(draftUsable(draft({ kind: 'poll' }), NOW), false)
})

test('titre, légende ou fichier : brouillon repris', () => {
  assert.equal(draftUsable(draft({ title: 'Tuto' }), NOW), true)
  assert.equal(draftUsable(draft({ caption: '#tag' }), NOW), true)
  assert.equal(draftUsable(draft({ video }), NOW), true)
  assert.equal(draftUsable(draft({ image: video }), NOW), true)
  assert.equal(draftUsable(draft({ sound: video }), NOW), true)
  assert.equal(draftUsable(draft({ items: [video] }), NOW), true)
  assert.equal(draftUsable(draft({ items: [] }), NOW), false)
  assert.equal(draftUsable(draft({ kind: 'story', attachment: video }), NOW), true)
  assert.equal(draftStep(draft({ kind: 'document', attachment: video, step: 3 })), 2)
})

test('saisie Threads seule (sondage) : brouillon repris', () => {
  const threads = { choices: ['Oui', ''], longText: '', suites: [] }
  assert.equal(draftUsable(draft({ kind: 'poll', threads }), NOW), true)
})

test('plus de 7 jours : brouillon oublié', () => {
  assert.equal(draftUsable(draft({ title: 'Tuto', savedAt: NOW - DRAFT_MAX_AGE_MS }), NOW), true)
  assert.equal(draftUsable(draft({ title: 'Tuto', savedAt: NOW - DRAFT_MAX_AGE_MS - 1 }), NOW), false)
})

test('étape reprise : celle du brouillon, les réglages reviennent aux comptes', () => {
  assert.equal(draftStep(draft({ video, step: 2 })), 2)
  assert.equal(draftStep(draft({ video, step: 3 })), 2)
  assert.equal(draftStep(draft({ video, step: 1 })), 1)
  assert.equal(draftStep(draft({ kind: 'text', step: 2 })), 2)
  assert.equal(draftStep(draft({ kind: 'poll', step: 3 })), 2)
})

test('étape reprise : sans fichier ni texte seul, ou sans étape, on reste au début', () => {
  assert.equal(draftStep(draft({ title: 'Tuto', step: 2 })), null)
  assert.equal(draftStep(draft({ video })), null)
  assert.equal(draftStep(draft({ items: [], step: 2 })), null)
})
