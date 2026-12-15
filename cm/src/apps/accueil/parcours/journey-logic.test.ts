import { test } from 'node:test'
import assert from 'node:assert/strict'

const store = new Map<string, string>()
;(globalThis as { sessionStorage?: unknown }).sessionStorage = {
  getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v) }, removeItem: (k: string) => { store.delete(k) },
}
const { remaining, clockSkew, defaultPlannedAt, tooSoon, urgency, markExpired, expiredJourney, clearExpired, minutesLeft } = await import('./journey-logic.ts')
const { journeyOfPath, JOURNEY_PATHS } = await import('../../../lib/journeys.ts')

const T0 = Date.parse('2026-11-29T10:00:00Z')

test('compte à rebours : minutes et secondes, arrondi à la seconde supérieure, jamais négatif', () => {
  const end = '2026-11-29T10:15:00Z'
  assert.deepEqual(remaining(end, T0), { ms: 900_000, minutes: 15, seconds: 0, expired: false, known: true, label: '15:00' })
  assert.equal(remaining(end, T0 + 61_500).label, '13:59')
  assert.equal(remaining(end, T0 + 899_100).label, '0:01')
  const done = remaining(end, T0 + 901_000)
  assert.equal(done.expired, true)
  assert.equal(done.ms, 0)
  assert.equal(done.label, '0:00')
  assert.equal(remaining(null, T0).known, false)
  assert.equal(remaining('pas une date', T0).known, false)
})

test('le bandeau annonce les minutes qui restent (15 au départ), jamais plus que la durée laissée', () => {
  assert.equal(minutesLeft(900_000, 15), 15)
  assert.equal(minutesLeft(900_500, 15), 15)
  assert.equal(minutesLeft(13 * 60_000 + 1, 15), 14)
  assert.equal(minutesLeft(61_000, 15), 2)
  assert.equal(minutesLeft(60_000, 15), 1)
  assert.equal(minutesLeft(0, 15), 0)
})

test('le décalage d’horloge de l’appareil est corrigé par l’heure du serveur', () => {
  // L'appareil retarde de 2 minutes : le serveur dit 10:02 quand l'appareil croit 10:00.
  const skew = clockSkew('2026-11-29T10:02:00Z', T0)
  assert.equal(skew, 120_000)
  assert.equal(remaining('2026-11-29T10:15:00Z', T0, skew).label, '13:00')
  assert.equal(clockSkew(null, T0), 0)
})

test('heure proposée et heure trop proche (20 minutes au moins)', () => {
  const d = defaultPlannedAt(T0, 20)
  assert.ok(d.getTime() >= T0 + 60 * 60_000)
  assert.equal(d.getMinutes() % 15, 0)
  assert.equal(tooSoon(new Date(T0 + 19 * 60_000), T0, 20), true)
  assert.equal(tooSoon(new Date(T0 + 20 * 60_000), T0, 20), false)
  assert.equal(tooSoon(new Date(T0 + 60_000), T0, 0), false)
  assert.equal(urgency(2 * 60_000), 'urgent')
  assert.equal(urgency(10 * 60_000), 'ok')
})

test('expiration gardée dans l’onglet jusqu’à « Recommencer »', () => {
  assert.equal(expiredJourney(), null)
  markExpired('planifier')
  assert.equal(expiredJourney(), 'planifier')
  clearExpired()
  assert.equal(expiredJourney(), null)
})

test('adresses des parcours : une seule table', () => {
  assert.equal(journeyOfPath(JOURNEY_PATHS.planifier), 'planifier')
  assert.equal(journeyOfPath('/parcours/classique/'), 'classique')
  assert.equal(journeyOfPath('/planning'), null)
})
