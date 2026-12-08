import { test } from 'node:test'
import assert from 'node:assert/strict'
import { countTone, FLOW, greetName, networkTarget, progress, QUESTIONS, resumeScreen, validHandle } from './waitlist-wizard.ts'

test('reprise : l’écran qui suit la dernière étape franchie', () => {
  assert.equal(resumeScreen(0), 'intro')
  assert.equal(resumeScreen(null), 'intro')
  assert.equal(resumeScreen(1), 'role')
  assert.equal(resumeScreen(4), 'price')
  assert.equal(resumeScreen(6), 'message')
  assert.equal(resumeScreen(7), 'message')       // finalisé : la page affiche le ticket, pas cet écran
  assert.equal(QUESTIONS, 6)
  assert.equal(FLOW[0], 'intro')
})

test('progression : 40 % à la première question, 90 % à la dernière, 100 % au ticket', () => {
  assert.equal(progress('intro'), 0)
  assert.equal(progress('role'), 40)
  assert.equal(progress('networks'), 60)
  assert.equal(progress('message'), 90)
  assert.equal(progress('ticket'), 100)
})

test('compteur des réseaux : objectif plafonné, gris à zéro, orange en dessous, vert atteint', () => {
  assert.equal(networkTarget(null), 1)
  assert.equal(networkTarget('1'), 1)
  assert.equal(networkTarget('2-5'), 2)
  assert.equal(networkTarget('6-20'), 5)
  assert.equal(networkTarget('20+'), 5)
  assert.equal(countTone(0, 2), 'none')
  assert.equal(countTone(1, 2), 'low')
  assert.equal(countTone(2, 2), 'ok')
  assert.equal(countTone(7, 5), 'ok')
})

test('pseudos : même règle que l’API', () => {
  assert.ok(validHandle('instagram', '@kiwi.signal'))
  assert.ok(validHandle('instagram', 'https://www.instagram.com/kiwi.signal/'))
  assert.ok(validHandle('tiktok', 'https://www.tiktok.com/@kiwi_signal'))
  assert.ok(validHandle('tiktok', ''))
  assert.ok(!validHandle('tiktok', 'pas un pseudo !'))
  assert.ok(validHandle('youtube', 'ghosthandsmusic'))
  assert.ok(validHandle('youtube', 'https://www.youtube.com/@ghost'))
  assert.ok(!validHandle('youtube', 'https://evil.example/x'))
  assert.ok(validHandle('threads', 'https://www.threads.net/@kiwi.signal'))
  assert.ok(validHandle('threads', '@kiwi_signal'))
  assert.ok(!validHandle('threads', 'pas un pseudo'))
  assert.ok(validHandle('facebook', 'Kiwi.Signal'))
  assert.ok(validHandle('facebook', 'https://www.facebook.com/profile.php?id=1000123'))
  assert.ok(!validHandle('facebook', 'https://evil.example/x'))
  assert.ok(!validHandle('facebook', 'Ma Page'))
})

test('prénom de l’accueil : le premier mot', () => {
  assert.equal(greetName('  Nathan Provost '), 'Nathan')
  assert.equal(greetName(''), '')
})
