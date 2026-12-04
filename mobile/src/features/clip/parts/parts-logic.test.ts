import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  durationChoice, durationOf, heatBands, heatDuration, heatPeaks, kTokens, sliderFraction, sliderValue, snapValue,
} from './parts-logic.ts'
import type { Source } from '../../../core/clip.ts'

const src = (o: Partial<Source>): Source => ({ kind: 'url', ...o })

test('heatDuration : durée donnée, puis fiche, puis fin de la courbe', () => {
  assert.equal(heatDuration(src({ duration: 300 }), 120), 120)
  assert.equal(heatDuration(src({ duration: 300 }), 0), 300)
  assert.equal(heatDuration(src({ heatmap: [[0, 10, 0.2], [10, 20, 0.9]] }), null), 20)
  assert.equal(heatDuration(null, null), 0)
})

test('heatBands : position et largeur minimale', () => {
  const bands = heatBands([{ id: 'a', start: 30, end: 60 }, { id: 'b', start: 90, end: 90.1 }], 120, 240)
  assert.deepEqual(bands[0], { id: 'a', x: 60, w: 60 })
  assert.equal(bands[1].x, 180)
  assert.equal(bands[1].w, 2)
  assert.deepEqual(heatBands([{ id: 'a', start: 0, end: 1 }], 0, 240), [])
})

test('heatPeaks : 5 premiers pics, même hauteur que la courbe', () => {
  const peaks = Array.from({ length: 8 }, (_, i) => ({ t: i * 10, value: 1 }))
  const out = heatPeaks(peaks, 100, 200, 70)
  assert.equal(out.length, 5)
  assert.deepEqual(out[1], { t: 10, x: 20, y: 2 })
  assert.equal(heatPeaks([{ t: 50, value: 0 }], 100, 200, 70)[0].y, 70)
  assert.deepEqual(heatPeaks(undefined, 100, 200, 70), [])
})

test('snapValue : bornes et pas, sans erreur d’arrondi', () => {
  assert.equal(snapValue(0.713, 0.4, 0.95, 0.01), 0.71)
  assert.equal(snapValue(2, 0.4, 0.95, 0.01), 0.95)
  assert.equal(snapValue(-1, 0, 0.3, 0.01), 0)
  assert.equal(snapValue(0.1 + 0.2, 0, 1, 0.1), 0.3)
  assert.equal(snapValue(7, 1, 24, 1), 7)
  assert.equal(snapValue(2.26, 0.5, 4, 0.25), 2.25)
})

test('sliderValue et sliderFraction : position sur la piste', () => {
  assert.equal(sliderValue(0, 200, 0.4, 0.95, 0.01), 0.4)
  assert.equal(sliderValue(200, 200, 0.4, 0.95, 0.01), 0.95)
  assert.equal(sliderValue(500, 200, 0, 10, 1), 10)
  assert.equal(sliderValue(-20, 200, 0, 10, 1), 0)
  assert.equal(sliderValue(100, 200, 0, 10, 1), 5)
  assert.equal(sliderValue(50, 0, 3, 10, 1), 3)
  assert.equal(sliderFraction(5, 0, 10), 0.5)
  assert.equal(sliderFraction(20, 0, 10), 1)
  assert.equal(sliderFraction(5, 5, 5), 0)
})

test('durationChoice et durationOf : préréglage ou « autre »', () => {
  assert.equal(durationChoice(20, 60), '1')
  assert.equal(durationChoice(10, 45), 'autre')
  assert.deepEqual(durationOf('2'), { min_sec: 30, max_sec: 90 })
  assert.equal(durationOf('autre'), null)
  assert.equal(durationOf('9'), null)
})

test('kTokens : milliers arrondis', () => {
  assert.equal(kTokens(12600), 13)
  assert.equal(kTokens(null), 0)
})
