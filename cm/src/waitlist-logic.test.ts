import { test } from 'node:test'
import assert from 'node:assert/strict'
import { nameFromEmail, otherChapoteApps, waitlistFirstName } from './waitlist-logic.ts'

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
