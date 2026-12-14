// FICHIER COPIÉ depuis shared/cm-core/socle/forecast.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { grid, parseShown, range, score, shownValue, sourceLabel, verdict, withForecast, type Forecast, type ForecastKpi } from './forecast.ts'

const k = (metric: ForecastKpi['metric'], horizon_h: number, low: number, mid: number, high: number, actual?: number): ForecastKpi =>
  ({ metric, horizon_h, low, mid, high, revised: null, actual: actual === undefined ? null : { value: actual, age_h: horizon_h, source: 'cm' }, hit: null })
const f = (kpis: ForecastKpi[]): Forecast => ({ stage: 'pre', made_at: null, as_of: null, source: 'routine:claude-cloud', model: null, note: null, kpis })

test('bouton éteint par défaut, valeur stockée', () => {
  assert.equal(parseShown(null), false)
  assert.equal(parseShown('0'), false)
  assert.equal(parseShown('oui'), false)
  assert.equal(parseShown(shownValue(true)), true)
  assert.equal(parseShown(shownValue(false)), false)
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
  assert.deepEqual(score([f([k('views', 24, 10, 20, 30, 25), k('views', 72, 10, 20, 30, 50), k('likes', 24, 1, 2, 3)]), undefined, null]), { hits: 1, known: 2 })
})

test('fourchette, source, éléments avec prévision', () => {
  assert.equal(range({ low: 1200, high: 4500 }, n => `${n / 1000} k`), '1.2 k – 4.5 k')
  assert.equal(range({ low: 3, high: 3 }, String), '3')
  assert.equal(sourceLabel('mcp:anthropic'), 'IA (MCP)')
  assert.equal(sourceLabel('routine:claude-cloud'), 'routine')
  assert.deepEqual(withForecast([{ id: 1, forecast: f([]) }, { id: 2 }, { id: 3, forecast: null }]).map(x => x.id), [1])
})

test('lecture : ton du réel, bilan, échelle, temps restant, origine, signe', async () => {
  const { tone, overall, scale, pct, until, basis, signed } = await import('./forecast.ts')
  assert.equal(tone(k('views', 24, 10, 20, 30, 40)), 'good')
  assert.equal(tone(k('views', 24, 10, 20, 30, 25)), 'normal')
  assert.equal(tone(k('views', 24, 10, 20, 30, 5)), 'bad')
  assert.equal(tone(k('views', 24, 10, 20, 30)), null)
  // Bilan : vues au dernier horizon connu.
  assert.equal(overall(f([k('views', 24, 10, 20, 30, 40), k('views', 72, 10, 20, 30, 15), k('views', 168, 10, 20, 30)])), 'normal')
  assert.equal(overall(f([k('views', 24, 10, 20, 30)])), null)
  assert.equal(scale([k('views', 24, 10, 20, 100, 200), null]), 216)
  assert.equal(pct(300, 200), 100)
  const now = Date.parse('2026-12-04T12:00:00Z')
  assert.deepEqual(until('2026-12-04T10:00:00Z', 24, now), { key: 'dans {n} h', n: 22 })
  assert.deepEqual(until('2026-12-04T10:00:00Z', 168, now), { key: 'dans {n} j', n: 7 })
  assert.equal(until('2026-12-01T10:00:00Z', 24, now), null)
  assert.equal(until('2026-12-05T10:00:00Z', 0, now)?.key, 'dans {n} h')
  assert.deepEqual(basis('102 vidéos antérieures (instagram), catégorie « vectoriel » ; courbe 0.05/0.00'), { key: 'd’après {n} vidéos du compte', n: 102 })
  assert.equal(basis('note libre'), null)
  assert.equal(signed('followers', 2.4, String), '+2')
  assert.equal(signed('views', 2.4, String), '2')
})

test('raison d’une prévision absente', async () => {
  const { missingReason } = await import('./forecast.ts')
  const now = Date.parse('2026-12-04T12:00:00Z')
  assert.match(missingReason(['threads', 'facebook'], '2026-12-05T10:00:00Z', now), /ce réseau/)
  assert.match(missingReason(['instagram'], '2026-12-05T10:00:00Z', now), /^Pas encore de prévision/)
  assert.match(missingReason(['youtube'], '2026-11-27T10:00:00Z', now), /pas assez de vidéos/)
})

test('réel du moment et prévision reconstituée', async () => {
  const { today, rebuilt } = await import('./forecast.ts')
  const now = Date.parse('2026-12-04T12:00:00Z')
  assert.deepEqual(today({ at: '2026-11-22T10:00:00Z', views: 20400 }, now), { views: 20400, days: 12 })
  assert.equal(today({ at: '2026-12-05T10:00:00Z', views: 3 }, now), null)
  assert.equal(today({ at: '2026-12-01T10:00:00Z', views: null }, now), null)
  assert.equal(rebuilt({ ...f([]), model: 'stats-v1.2+reconstituee' }), true)
  assert.equal(rebuilt(f([])), false)
})
