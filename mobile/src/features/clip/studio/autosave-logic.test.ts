import { test } from 'node:test'
import assert from 'node:assert/strict'
import { AUTOSAVE_START, SAVE_LABEL, autosave, canSend, hasUnsaved, needsSave, saveStatus, type AutosaveEvent, type AutosaveState } from './autosave-logic.ts'

const run = (...events: AutosaveEvent[]): AutosaveState => events.reduce(autosave, AUTOSAVE_START)
const label = (s: AutosaveState) => SAVE_LABEL[saveStatus(s)]

test('rien de modifié : enregistré, rien à envoyer', () => {
  assert.equal(label(AUTOSAVE_START), 'Enregistré')
  assert.equal(needsSave(AUTOSAVE_START), false)
})

test('modification → « Modifié »', () => {
  const s = run({ type: 'edit' })
  assert.equal(label(s), 'Modifié')
  assert.equal(needsSave(s), true)
})

test('envoi → « Enregistrement… »', () => {
  assert.equal(label(run({ type: 'edit' }, { type: 'send', rev: 1 })), 'Enregistrement…')
})

test('réponse de la même révision → « Enregistré »', () => {
  const s = run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'ok', rev: 1 })
  assert.equal(label(s), 'Enregistré')
  assert.equal(needsSave(s), false)
  assert.equal(s.sending, null)
})

test('réponse d’une révision plus ancienne → reste « Modifié »', () => {
  const s = run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'edit' }, { type: 'ok', rev: 1 })
  assert.equal(label(s), 'Modifié')
  assert.equal(needsSave(s), true)
  assert.equal(label(autosave(autosave(s, { type: 'send', rev: 2 }), { type: 'ok', rev: 2 })), 'Enregistré')
})

test('modification pendant un envoi : « Modifié », pas « Enregistrement… »', () => {
  assert.equal(label(run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'edit' })), 'Modifié')
})

test('erreur → « Non enregistré », puis « Modifié » à la modification suivante', () => {
  const s = run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'fail', rev: 1 })
  assert.equal(label(s), 'Non enregistré')
  assert.equal(needsSave(s), true)
  assert.equal(label(autosave(s, { type: 'edit' })), 'Modifié')
})

test('échec d’un envoi ancien quand une révision plus récente est déjà enregistrée : enregistré', () => {
  const s = run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'edit' }, { type: 'send', rev: 2 }, { type: 'ok', rev: 2 }, { type: 'fail', rev: 1 })
  assert.equal(label(s), 'Enregistré')
})

test('un seul envoi à la fois : une modification pendant l’envoi attend sa réponse', () => {
  assert.equal(canSend(AUTOSAVE_START), false)
  const sending = run({ type: 'edit' }, { type: 'send', rev: 1 }, { type: 'edit' })
  assert.equal(needsSave(sending), true)
  assert.equal(canSend(sending), false)
  const back = autosave(sending, { type: 'ok', rev: 1 })
  assert.equal(label(back), 'Modifié')
  assert.equal(canSend(back), true)
  const failed = autosave(sending, { type: 'fail', rev: 1 })
  assert.equal(canSend(failed), true)
})

test('départ du studio : seule une révision non confirmée d’un projet modifiable reste à envoyer', () => {
  assert.equal(hasUnsaved(false, 3, 2), true)
  assert.equal(hasUnsaved(false, 2, 2), false)
  assert.equal(hasUnsaved(false, 0, 0), false)
  assert.equal(hasUnsaved(true, 3, 2), false)
})
