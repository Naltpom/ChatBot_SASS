// FICHIER COPIÉ depuis shared/cm-core/waitlist.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  BETA_ACCOUNTS, BETA_PRICES, BETA_ROLES, greetName, handleError, nameFromEmail, otherChapoteApps, validHandle, waitlistFirstName,
} from './waitlist.ts'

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

test('prénom de l’accueil : le premier mot', () => {
  assert.equal(greetName('  Nathan Provost '), 'Nathan')
  assert.equal(greetName(''), '')
})

test('pseudos : même règle que l’API', () => {
  assert.ok(validHandle('instagram', '@kiwi.signal'))
  assert.ok(validHandle('instagram', 'https://www.instagram.com/kiwi.signal/'))
  assert.ok(validHandle('tiktok', 'https://www.tiktok.com/@kiwi_signal'))
  assert.ok(validHandle('tiktok', ''))
  assert.ok(validHandle('instagram', '   '))                     // champ laissé vide : facultatif
  assert.ok(!validHandle('tiktok', 'pas un pseudo !'))
  assert.ok(!validHandle('instagram', 'élodie'))                // accent refusé par l'API
  assert.ok(validHandle('youtube', 'ghosthandsmusic'))
  assert.ok(validHandle('youtube', 'https://www.youtube.com/@ghost'))
  assert.ok(!validHandle('youtube', 'https://evil.example/x'))
  assert.notEqual(handleError('youtube'), handleError('tiktok'))
})

test('choix du questionnaire : valeurs du contrat de l’API, sans doublon', () => {
  assert.deepEqual(BETA_ROLES.map(r => r[0]), ['cm', 'createur', 'agence', 'marque', 'autre'])
  assert.deepEqual(BETA_ACCOUNTS.map(r => r[0]), ['1', '2-5', '6-20', '20+'])
  assert.deepEqual(BETA_PRICES.map(r => r[0]), ['gratuit', '0-5', '5-10', '10-20', '20-50', '50+', 'nsp'])
})

test('compte Chapote venu d’une autre app : les apps où il a déjà accès', () => {
  assert.deepEqual(otherChapoteApps(null), [])
  assert.deepEqual(otherChapoteApps({}), [])
  assert.deepEqual(otherChapoteApps({ memberships: [{ app: 'cm', status: 'waitlist' }] }), [])
  assert.deepEqual(otherChapoteApps({ memberships: [
    { app: 'chapote', status: 'active' }, { app: 'cm', status: 'waitlist' }, { app: 'music', status: 'active' }, { app: 'emails', status: 'blocked' },
  ] }), ['chapote.fr', 'music.chapote.fr'])
})
