import { test } from 'node:test'
import assert from 'node:assert/strict'
import { timeProblems, type TimeAccount, type TimeInput, type Tr } from './composer-time-logic.ts'

const tr: Tr = (fr, vars) => fr.replaceAll(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? String(vars[k]) : m))
const REF = Date.parse('2026-12-07T08:00:00Z')
const plus = (min: number) => new Date(REF + min * 60000).toISOString()
const A: TimeAccount = { platform: 'instagram', id: 1, name: 'compte.un' }
const B: TimeAccount = { platform: 'tiktok', id: 2, name: 'compte.deux' }
const input = (patch: Partial<TimeInput>): TimeInput => ({ when: 'at', at: plus(30), sameTime: true, times: {}, chosen: [A], ...patch })
const SAME = 'Choisissez une heure au moins 15 minutes plus tard.'

test('« Tout de suite » : aucun message, même avec une heure passée', () => {
  assert.deepEqual(timeProblems(REF, input({ when: 'now', at: plus(-5) }), tr), [])
})

test('même heure pour tous : bloqué à 13 min, accepté à 15 min', () => {
  assert.deepEqual(timeProblems(REF, input({ at: plus(13) }), tr), [SAME])
  assert.deepEqual(timeProblems(REF, input({ at: plus(15) }), tr), [])
})

test('seuil à 14 min de la référence', () => {
  assert.deepEqual(timeProblems(REF, input({ at: new Date(REF + 14 * 60000 - 1).toISOString() }), tr), [SAME])
  assert.deepEqual(timeProblems(REF, input({ at: plus(14) }), tr), [])
})

test('heure par compte : un compte sans heure propre ne bloque pas, même si l’heure commune est trop proche', () => {
  assert.deepEqual(timeProblems(REF, input({ sameTime: false, at: plus(5), times: {} }), tr), [])
})

test('heure par compte : seul le compte trop tôt est nommé', () => {
  const times = { 'instagram:1': plus(30), 'tiktok:2': plus(10) }
  assert.deepEqual(timeProblems(REF, input({ sameTime: false, chosen: [A, B], times }), tr),
    ['compte.deux : choisissez une heure au moins 15 minutes plus tard.'])
})

test('la référence passée en argument fait l’instant du contrôle', () => {
  const v = input({ at: plus(20) })
  assert.deepEqual(timeProblems(REF, v, tr), [])
  assert.deepEqual(timeProblems(REF + 7 * 60000, v, tr), [SAME])
})
