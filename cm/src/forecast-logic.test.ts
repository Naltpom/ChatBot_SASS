// Règles communes (tableau, verdict, fourchette…) : core/forecast.test.ts. Ici : le bouton retenu dans le navigateur.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readShown, saveShown, FORECAST_KEY } from './forecast-logic.ts'

test('bouton éteint par défaut, retenu sur l’appareil', () => {
  const mem = new Map<string, string>()
  const store = { getItem: (x: string) => mem.get(x) ?? null, setItem: (x: string, v: string) => { mem.set(x, v) } }
  assert.equal(readShown(store), false)
  saveShown(store, true)
  assert.equal(mem.get(FORECAST_KEY), '1')
  assert.equal(readShown(store), true)
  saveShown(store, false)
  assert.equal(readShown(store), false)
  assert.equal(readShown(null), false)
  assert.equal(readShown({ getItem: () => { throw new Error('refusé') } }), false)
})
