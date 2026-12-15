// FICHIER COPIÉ depuis shared/cm-core/socle/dates.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dayKey, partsOf, toLocalInput } from './dates.ts'

// Dates construites en heure locale : les sorties attendues ne dépendent pas du fuseau de la machine.
const at = (y: number, mo: number, d: number, h = 0, mi = 0) => new Date(y, mo - 1, d, h, mi)

test('dayKey : jour local sur 2 chiffres, année telle quelle', () => {
  assert.equal(dayKey(at(2026, 1, 1)), '2026-01-01')
  assert.equal(dayKey(at(2026, 1, 1, 23, 59)), '2026-01-01')
  assert.equal(dayKey(at(2026, 12, 31, 23, 59)), '2026-12-31')
  assert.equal(dayKey(at(2028, 2, 29, 12, 0)), '2028-02-29')
  assert.equal(dayKey(at(2027, 3, 7, 0, 0)), '2027-03-07')
  assert.equal(dayKey(at(999, 5, 9)), '999-05-09')
})

test('toLocalInput : valeur de datetime-local en heure locale', () => {
  assert.equal(toLocalInput(at(2026, 1, 1, 0, 0)), '2026-01-01T00:00')
  assert.equal(toLocalInput(at(2026, 12, 31, 23, 59)), '2026-12-31T23:59')
  assert.equal(toLocalInput(at(2028, 2, 29, 7, 5)), '2028-02-29T07:05')
  assert.equal(toLocalInput(at(2027, 3, 7, 9, 3)), '2027-03-07T09:03')
  assert.equal(toLocalInput(at(999, 5, 9, 14, 30)), '999-05-09T14:30')
})

test('partsOf : cinq cases en texte', () => {
  assert.deepEqual(partsOf(at(2026, 1, 1, 0, 0)), { day: '01', month: '01', year: '2026', hour: '00', minute: '00' })
  assert.deepEqual(partsOf(at(2026, 12, 31, 23, 59)), { day: '31', month: '12', year: '2026', hour: '23', minute: '59' })
  assert.deepEqual(partsOf(at(2028, 2, 29, 7, 5)), { day: '29', month: '02', year: '2028', hour: '07', minute: '05' })
  assert.deepEqual(partsOf(at(999, 5, 9, 14, 30)), { day: '09', month: '05', year: '999', hour: '14', minute: '30' })
})
