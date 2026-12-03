// FICHIER COPIÉ depuis shared/cm-core/dates.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { addDays, cap, dayKey, frameTime, sameDay, startOfWeek, toLocalInput } from './dates.ts'

test('dayKey, addDays, startOfWeek, sameDay : heure locale', () => {
  const d = new Date(2026, 11, 3, 23, 30)            // jeudi 3 décembre 2026, 23 h 30
  assert.equal(dayKey(d), '2026-12-03')
  assert.equal(dayKey(addDays(d, 29)), '2027-01-01')
  assert.equal(addDays(d, 1).getHours(), 0)          // minuit du jour suivant
  assert.equal(dayKey(startOfWeek(d)), '2026-11-30')  // lundi
  assert.equal(dayKey(startOfWeek(new Date(2026, 11, 6))), '2026-11-30')   // un dimanche : le lundi d'avant
  assert.equal(dayKey(startOfWeek(new Date(2026, 10, 30, 8))), '2026-11-30')
  assert.equal(sameDay(d, new Date(2026, 11, 3, 1)), true)
  assert.equal(sameDay(d, addDays(d, 1)), false)
})

test('toLocalInput : valeur d’un champ datetime-local', () => {
  assert.equal(toLocalInput(new Date(2026, 0, 5, 9, 7)), '2026-01-05T09:07')
})

test('cap : majuscule à la première lettre seulement', () => {
  assert.equal(cap('dimanche 29 nov.'), 'Dimanche 29 nov.')
  assert.equal(cap(''), '')
})

test('frameTime : m:ss.cc', () => {
  assert.equal(frameTime(0), '0:00.00')
  assert.equal(frameTime(3.5), '0:03.50')
  assert.equal(frameTime(75.25), '1:15.25')
})
