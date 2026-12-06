import { test } from 'node:test'
import assert from 'node:assert/strict'
import { confirmCheckFailure, nameFromEmail, needsEmailConfirmation, otherChapoteApps, waitlistFirstName, waitlistPosition } from './waitlist-logic.ts'

test('le début de l’adresse e-mail n’est jamais pris pour un prénom', () => {
  assert.equal(waitlistFirstName({ name: 'attente-m', email: 'attente-m@chapote.fr' }), '')
  assert.equal(waitlistFirstName({ name: 'nathan.provost', email: 'Nathan.Provost@gmail.com' }), '')
  assert.equal(waitlistFirstName({ name: 'nathan@gmail.com', email: 'nathan@gmail.com' }), '')
  assert.equal(waitlistFirstName({ name: 'Nouveau compte', email: 'x@y.fr' }), '')
  assert.equal(waitlistFirstName({ name: '', email: 'x@y.fr' }), '')
  assert.equal(waitlistFirstName(null), '')
  // Adresse tapée avec des majuscules (clavier du téléphone) : le nom les garde, l'adresse enregistrée non.
  assert.equal(waitlistFirstName({ name: 'Attente-m', email: 'attente-m@chapote.fr' }), '')
  assert.equal(waitlistFirstName({ name: 'Nathan.Provost', email: 'nathan.provost@gmail.com' }), '')
  assert.equal(waitlistFirstName({ name: 'nathan', email: 'nathan@gmail.com' }), '')
  // L'app coupe le nom posé à l'inscription à 60 caractères.
  const long = 'a'.repeat(70)
  assert.equal(nameFromEmail(long.slice(0, 60), `${long}@y.fr`), true)
})

test('un vrai prénom est proposé', () => {
  assert.equal(waitlistFirstName({ name: 'Nathan Provost', email: 'np@gmail.com' }), 'Nathan Provost')   // Google
  assert.equal(waitlistFirstName({ name: 'Nathan', email: 'nathan@gmail.com' }), 'Nathan')               // saisi ici
  assert.equal(waitlistFirstName({ name: 'attente-m', email: 'attente-m@chapote.fr' }, ' Camille '), 'Camille')
  assert.equal(waitlistFirstName({ name: '  Léa   Martin ', email: 'l@y.fr' }), 'Léa Martin')
})

test('compte Chapote venu d’une autre app : les apps où il a déjà accès', () => {
  assert.deepEqual(otherChapoteApps(null), [])
  assert.deepEqual(otherChapoteApps({}), [])
  assert.deepEqual(otherChapoteApps({ memberships: [{ app: 'cm', status: 'waitlist' }] }), [])
  assert.deepEqual(otherChapoteApps({ memberships: [
    { app: 'chapote', status: 'active' }, { app: 'cm', status: 'waitlist' }, { app: 'music', status: 'active' }, { app: 'emails', status: 'blocked' },
  ] }), ['chapote.fr', 'music.chapote.fr'])
})

test('adresse e-mail à confirmer : la carte s’affiche, sans numéro', () => {
  assert.equal(needsEmailConfirmation({ email_confirmed: false, position: null }), true)
  assert.equal(waitlistPosition({ email_confirmed: false, position: null }), null)
  assert.equal(waitlistPosition({ email_confirmed: false, position: 12 }), null)
})

test('adresse confirmée : pas de carte, le numéro de l’API', () => {
  assert.equal(needsEmailConfirmation({ email_confirmed: true, position: 12 }), false)
  assert.equal(waitlistPosition({ email_confirmed: true, position: 12 }), 12)
  assert.equal(waitlistPosition({ email_confirmed: true, position: null }), null)
})

test('état de la liste d’attente pas encore lu : ni carte ni numéro', () => {
  assert.equal(needsEmailConfirmation(null), false)
  assert.equal(needsEmailConfirmation(undefined), false)
  assert.equal(waitlistPosition(null), null)
})

test('« J’ai confirmé » : réseau ou serveur indisponible distingués d’un refus', () => {
  assert.equal(confirmCheckFailure({ status: 0 }), 'offline')
  assert.equal(confirmCheckFailure({ status: 503 }), 'offline')
  assert.equal(confirmCheckFailure(new TypeError('Failed to fetch')), 'offline')
  assert.equal(confirmCheckFailure(null), 'offline')
  assert.equal(confirmCheckFailure({ status: 429 }), 'failed')
  assert.equal(confirmCheckFailure({ status: 403 }), 'failed')
})
