import { test } from 'node:test'
import assert from 'node:assert/strict'
import { grid, range, readShown, saveShown, score, sourceLabel, verdict, FORECAST_KEY } from './forecast-logic.ts'
import type { Forecast, ForecastKpi } from './api'

const k = (metric: ForecastKpi['metric'], horizon_h: number, low: number, mid: number, high: number, actual?: number): ForecastKpi =>
  ({ metric, horizon_h, low, mid, high, revised: null, actual: actual === undefined ? null : { value: actual, age_h: horizon_h, source: 'cm' }, hit: null })
const f = (kpis: ForecastKpi[]): Forecast => ({ stage: 'pre', made_at: null, as_of: null, source: 'routine:claude-cloud', model: null, note: null, kpis })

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

test('tableau mesures × horizons, mesures montrées seulement', () => {
  const g = grid(f([k('likes', 24, 1, 2, 3), k('views', 168, 10, 20, 30), k('views', 24, 1, 5, 9), k('shares', 24, 0, 1, 2)]))
  assert.deepEqual(g.map(r => r.metric), ['views', 'likes'])
  assert.deepEqual(g[0].cells.map(c => c?.mid ?? null), [5, null, 20])
})

test('réel dans la fourchette, au-dessus, en dessous', () => {
  assert.equal(verdict(k('views', 24, 10, 20, 30)), null)
  assert.equal(verdict(k('views', 24, 10, 20, 30, 30)), 'hit')
  assert.equal(verdict(k('views', 24, 10, 20, 30, 31)), 'over')
  assert.equal(verdict(k('views', 24, 10, 20, 30, 2)), 'under')
  assert.deepEqual(score([f([k('views', 24, 10, 20, 30, 25), k('views', 72, 10, 20, 30, 50), k('likes', 24, 1, 2, 3)]), undefined]), { hits: 1, known: 2 })
})

test('fourchette et source', () => {
  assert.equal(range({ low: 1200, high: 4500 }, n => `${n / 1000} k`), '1.2 k – 4.5 k')
  assert.equal(range({ low: 3, high: 3 }, String), '3')
  assert.equal(sourceLabel('mcp:anthropic'), 'IA (MCP)')
  assert.equal(sourceLabel('routine:claude-cloud'), 'routine')
})
