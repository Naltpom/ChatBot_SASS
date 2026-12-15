import { test } from 'node:test'
import assert from 'node:assert/strict'
import { Chrono, clock, countdown, remarks } from './waitlist-chrono.ts'

const fakeClock = () => { let t = 0; return { now: () => t, go: (ms: number) => { t += ms } } }

test('chrono : temps actif par écran, intro hors chrono, pauses non comptées', () => {
  const c = fakeClock()
  const ch = new Chrono(null, c.now)
  ch.enter('intro'); c.go(8000)
  ch.enter('role'); c.go(3000); ch.touch(); c.go(500)
  assert.equal(Math.round(ch.elapsed()), 3500)                      // l'intro ne compte pas
  ch.pause(); c.go(60_000); ch.resume()                              // onglet caché une minute
  c.go(1000)
  ch.enter('accounts'); c.go(2000)
  ch.enter('role', true); c.go(1000)
  const s = ch.snapshot()
  assert.equal(s.active_ms, 7500)
  assert.deepEqual(s.steps.intro, { ms: 8000, first_ms: null, visits: 1 })
  assert.deepEqual(s.steps.role, { ms: 5500, first_ms: 3000, visits: 2 })
  assert.equal(s.backs, 1)
  assert.equal(s.resumes, 1)
})

test('chrono : reprend là où l’API l’avait laissé', () => {
  const c = fakeClock()
  const ch = new Chrono({ active_ms: 21_000, steps: { role: { ms: 4000, first_ms: 2000, visits: 1 } }, backs: 1, resumes: 0, edits: 0 }, c.now)
  ch.enter('networks'); c.go(4000)
  assert.equal(ch.elapsed(), 25_000)
  assert.equal(ch.snapshot().steps.role?.first_ms, 2000)
})

test('affichage : horloge et compte à rebours de la minute', () => {
  assert.equal(clock(0), '0:00')
  assert.equal(clock(65_400), '1:05')
  assert.deepEqual(countdown(0), { text: '1:00', over: false, left: 1 })
  assert.equal(countdown(17_200).text, '0:43')
  assert.deepEqual(countdown(67_000), { text: '+0:07', over: true, left: 0 })
})

test('phrases de fin : le temps, deux remarques au plus, le classement', () => {
  assert.deepEqual(remarks(null, { nets: 0, message: '' }), [])
  const fast = remarks({ active_ms: 31_000, steps: {}, backs: 0, resumes: 0, edits: 0 }, { nets: 1, message: '', fasterThan: 80 })
  assert.equal(fast[0].key.startsWith('Bouclé en {s} secondes'), true)
  assert.deepEqual(fast[1], { key: 'Plus rapide que {p} % des inscrits.', vars: { p: 80 } })
  const slow = remarks({
    active_ms: 150_000, backs: 3, resumes: 1, edits: 0,
    steps: { intro: { ms: 30_000, first_ms: null, visits: 1 }, role: { ms: 20_000, first_ms: 18_000, visits: 1 }, networks: { ms: 50_000, first_ms: 3000, visits: 1 } },
  }, { nets: 5, message: '', fasterThan: 20 })
  assert.equal(slow.length, 4)                                       // temps + 2 remarques + classement
  assert.equal(slow[0].vars?.m, 2)
  assert.equal(slow[1].vars?.s, 18)                                  // la plus marquante d'abord (l'intro, en story, n'en a plus)
  assert.deepEqual(slow[3], { key: 'Plus posé que {p} % des inscrits.', vars: { p: 80 } })
  const nets = remarks({ active_ms: 50_000, steps: { networks: { ms: 45_000, first_ms: 1000, visits: 1 } }, backs: 0, resumes: 0, edits: 0 }, { nets: 2, message: '' })
  assert.equal(nets[1].key.includes('retrouver ses propres pseudos'), true)
})
