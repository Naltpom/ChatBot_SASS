// FICHIER COPIÉ depuis shared/cm-core/compose-dates.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Jour et heure de la Nouvelle publication : cases de date, créneaux, heures trop proches (règle de chaque projet),
// légende, titre proposé, publications voisines. Cas du site (cm/src/compose.ts) et de l'app (planning.test.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  CAPTION_MAX, captionCount, dateOrder, daySlots, earliestSlot, editPart, fromParts, leadIssue, longDate, nearbyPosts, partOrder, partsOf, slotIssue,
  titleFromFile, toSlot, tooClose,
} from './compose-dates.ts'

test('ordre des dates selon la langue, date en toutes lettres', () => {
  assert.deepEqual(dateOrder('fr-FR'), ['day', 'month', 'year'])
  assert.deepEqual(dateOrder('en-US'), ['month', 'day', 'year'])
  assert.deepEqual(partOrder('fr-FR'), ['day', 'month', 'year', 'hour', 'minute'])
  assert.match(longDate(new Date(2026, 10, 30, 19, 10), 'fr-FR'), /lundi 30 novembre 2026/)
})

test('saisie en 5 cases', () => {
  assert.equal(fromParts({ day: 31, month: 2, year: 2027, hour: 10, minute: 0 }), null)
  assert.equal(fromParts({ day: 30, month: 11, year: 2026, hour: 19, minute: 10 })?.getHours(), 19)
  assert.equal(fromParts({ day: NaN, month: 11, year: 2026, hour: 19, minute: 10 }), null)
  const txt = partsOf(new Date(2026, 10, 3, 9, 5))
  assert.deepEqual(txt, { day: '03', month: '11', year: '2026', hour: '09', minute: '05' })
  const ok = editPart(txt, 'hour', '1a8x')
  assert.equal(ok.txt.hour, '18'); assert.equal(ok.date?.getHours(), 18)
  assert.equal(editPart(txt, 'year', '202677').txt.year, '2026')
  assert.equal(editPart(txt, 'day', '31').date, null)       // 31 novembre
})

test('créneaux de 15 minutes, au moins 15 minutes après maintenant', () => {
  const at = (h: number, m: number, s = 0) => new Date(2026, 10, 25, h, m, s)
  const hm = (d: Date) => `${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`
  assert.equal(hm(earliestSlot(at(18, 7))), '25 18:30')
  assert.equal(hm(earliestSlot(at(18, 15))), '25 18:30')
  assert.equal(hm(earliestSlot(at(18, 15, 20))), '25 18:45')
  assert.equal(hm(earliestSlot(at(18, 0))), '25 18:15')
  assert.equal(hm(earliestSlot(at(23, 50))), '26 0:15')
  assert.deepEqual(daySlots(at(0, 0), at(22, 10)).map(hm), ['25 22:30', '25 22:45', '25 23:00', '25 23:15', '25 23:30', '25 23:45'])
  assert.equal(daySlots(new Date(2026, 10, 26), at(22, 10)).length, 96)
  assert.equal(hm(toSlot(at(9, 0), at(18, 7))), '25 18:30')
  assert.equal(hm(toSlot(new Date(2026, 10, 26, 9, 5), at(18, 7))), '26 9:15')
})

test('heure refusée : règle de l’app (créneaux) et règle du site (14 minutes)', () => {
  const now = new Date(2026, 10, 25, 18, 7).getTime()
  assert.equal(slotIssue(new Date(now - 3600e3), now), 'time_past')
  assert.equal(slotIssue(new Date(now + 5 * 60e3), now), 'time_too_close')
  assert.equal(slotIssue(new Date(2026, 10, 25, 18, 30), now), null)
  assert.equal(slotIssue(new Date(2026, 10, 25, 18, 29, 30), now), null)       // à une minute près
  assert.equal(leadIssue(new Date(now + 13 * 60e3), now), 'time_too_close')
  assert.equal(leadIssue(new Date(now - 3600e3), now), 'time_too_close')
  assert.equal(leadIssue(new Date(now + 14 * 60e3), now), null)
})

test('légende et titre proposé', () => {
  assert.deepEqual(captionCount('a #b #c'), { chars: 7, tags: 2 })
  assert.equal(CAPTION_MAX, 2200)
  assert.equal(titleFromFile('Clair de lune.final.mp4'), 'Clair de lune.final')
  assert.equal(titleFromFile(`${'x'.repeat(120)}.mov`).length, 100)
})

test('publications voisines du même compte, le même jour', () => {
  const at = new Date('2026-05-01T18:00:00')
  const items = [
    { platform: 'youtube', account_id: 2, at: new Date('2026-05-01T18:40:00').toISOString(), title: 'A', status: 'scheduled' },
    { platform: 'youtube', account_id: 2, at: new Date('2026-05-01T09:00:00').toISOString(), title: 'B', status: 'scheduled' },
    { platform: 'youtube', account_id: 2, at: new Date('2026-05-01T18:20:00').toISOString(), title: 'E', status: 'failed' },
    { platform: 'youtube', account_id: 2, at: new Date('2026-05-02T18:10:00').toISOString(), title: 'C', status: 'scheduled' },
    { platform: 'youtube', account_id: 3, at: new Date('2026-05-01T18:10:00').toISOString(), title: 'D', status: 'scheduled' },
    { platform: 'youtube', account_id: 2, at: new Date('2026-05-01T20:00:00').toISOString(), title: null },
  ]
  const near = nearbyPosts(items, [{ platform: 'youtube', id: 2 }], () => at)
  assert.deepEqual(near['youtube:2'].map(x => [x.title, x.minutes]), [['B', 540], ['A', 40], [null, 120]])
  assert.deepEqual(tooClose(near), ['youtube:2'])
})
