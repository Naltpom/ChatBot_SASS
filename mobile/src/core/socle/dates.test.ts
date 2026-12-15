// FICHIER COPIÉ depuis shared/cm-core/socle/dates.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dateBounds, dayKey, partOptions, toLocalInput, withPart } from './dates.ts'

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

const NOW = at(2026, 12, 15, 13, 32)

test('dateBounds : de dans 15 minutes arrondi aux 5 minutes suivantes à 23:55 le même jour 6 mois plus tard', () => {
  assert.deepEqual(dateBounds(NOW), { min: at(2026, 12, 15, 13, 50), max: at(2027, 6, 15, 23, 55) })
  assert.equal(dateBounds(at(2026, 12, 15, 13, 35)).min.getTime(), at(2026, 12, 15, 13, 50).getTime())
  assert.equal(dateBounds(new Date(2026, 11, 15, 13, 35, 10)).min.getTime(), at(2026, 12, 15, 13, 55).getTime())
  assert.equal(dateBounds(at(2026, 12, 15, 23, 58)).min.getTime(), at(2026, 12, 16, 0, 15).getTime())
  assert.equal(dateBounds(at(2026, 8, 31, 10, 0)).max.getTime(), at(2027, 2, 28, 23, 55).getTime())
})

test('partOptions : années, mois, jours, heures et minutes possibles entre maintenant et 6 mois', () => {
  const o = partOptions(at(2026, 12, 15, 15, 30), NOW)
  assert.deepEqual(o.year, [2026, 2027])
  assert.deepEqual(o.month, [12])
  assert.deepEqual(o.day, [15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31])
  assert.deepEqual(o.hour, [13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23])
  assert.deepEqual(o.minute, [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55])
  assert.deepEqual(partOptions(at(2026, 12, 15, 13, 55), NOW).minute, [50, 55])
  assert.deepEqual(partOptions(at(2026, 12, 15, 13, 40), NOW).minute, [40, 50, 55])
  const later = partOptions(at(2027, 2, 10, 9, 0), NOW)
  assert.deepEqual(later.month, [1, 2, 3, 4, 5, 6])
  assert.equal(later.day.length, 28)
  assert.deepEqual(partOptions(at(2027, 6, 1, 9, 0), NOW).day, range(1, 15))
})

test('partOptions : la valeur actuelle reste proposée, même hors des pas ou de la plage', () => {
  assert.deepEqual(partOptions(at(2026, 12, 20, 10, 17), NOW).minute, [0, 5, 10, 15, 17, 20, 25, 30, 35, 40, 45, 50, 55])
  const past = partOptions(at(2026, 11, 2, 8, 0), NOW)
  assert.deepEqual(past.month, [11, 12])
  assert.deepEqual(past.day, [2])
})

test('withPart : change une case et garde le reste de la date', () => {
  assert.equal(withPart(at(2026, 12, 15, 15, 30), 'day', 16, NOW).getTime(), at(2026, 12, 16, 15, 30).getTime())
  assert.equal(withPart(at(2026, 12, 15, 15, 30), 'minute', 45, NOW).getTime(), at(2026, 12, 15, 15, 45).getTime())
  assert.equal(withPart(at(2027, 1, 31, 15, 30), 'month', 2, NOW).getTime(), at(2027, 2, 28, 15, 30).getTime())
})

test('withPart : ce qui n’est plus possible prend la valeur possible la plus proche', () => {
  assert.equal(withPart(at(2026, 12, 20, 10, 0), 'day', 15, NOW).getTime(), at(2026, 12, 15, 13, 50).getTime())
  assert.equal(withPart(at(2026, 12, 20, 15, 30), 'year', 2027, NOW).getTime(), at(2027, 6, 15, 15, 30).getTime())
  assert.equal(withPart(at(2027, 1, 20, 15, 30), 'year', 2026, NOW).getTime(), at(2026, 12, 20, 15, 30).getTime())
})

test('withPart : les cases plus larges et une minute hors pas encore possible ne bougent pas', () => {
  assert.equal(withPart(at(2027, 9, 1, 9, 0), 'minute', 30, NOW).getTime(), at(2027, 9, 1, 9, 30).getTime())
  assert.equal(withPart(at(2026, 12, 20, 14, 17), 'day', 21, NOW).getTime(), at(2026, 12, 21, 14, 17).getTime())
})

test('partOptions : pas d’heure sautée le jour du passage à l’heure d’été', () => {
  assert.ok(partOptions(at(2027, 3, 28, 12, 0), NOW).hour.every(h => new Date(2027, 2, 28, h).getHours() === h))
})

const range = (a: number, b: number) => Array.from({ length: b - a + 1 }, (_, i) => a + i)
