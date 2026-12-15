import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip, Cut } from '../../../../core/apps/clip/jobs/clip.ts'
import { derushPreset } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { CUT_MIN_PX, cutAt, cutBoxes, derushKey, derushStale, rhythmOptions } from './derush-logic.ts'

const cut = (start: number, end: number, o: Partial<Cut> = {}): Cut => ({ start, end, kind: 'silence', reason: '', active: true, ...o })
const clip = (o: Partial<Clip>): Clip => ({
  id: 'c1', start: 10, end: 40, title: '', hook: '', reason: '', score: null, caption: '', hashtags: [], status: 'draft',
  derush: derushPreset('normal'), cuts: [cut(12, 13)], ...o,
})

test('derushStale : coupes à refaire seulement si bornes ou réglages ont changé depuis le calcul', () => {
  const c = clip({})
  const key = derushKey(c)
  assert.equal(derushStale(c, key), false)
  assert.equal(derushStale(c, undefined), false)
  assert.equal(derushStale({ ...c, end: 41 }, key), true)
  assert.equal(derushStale({ ...c, derush: derushPreset('nervous') }, key), true)
  assert.equal(derushStale({ ...c, end: 41, cuts: [] }, key), false)
  assert.equal(derushStale({ ...c, end: 41, derush: { rhythm: 'none' } }, key), false)
})

test('rhythmOptions : « Personnalisé » proposé seulement quand il est en cours', () => {
  assert.deepEqual(rhythmOptions('normal').map(o => o[0]), ['none', 'light', 'normal', 'nervous'])
  assert.deepEqual(rhythmOptions('custom').map(o => o[0]), ['none', 'light', 'normal', 'nervous', 'custom'])
  assert.equal(rhythmOptions('custom').at(-1)?.[1], 'Personnalisé')
})

test('cutBoxes : coupes rognées à la frise, largeur minimale, propositions repérées', () => {
  const cuts = [cut(5, 12), cut(20, 20.01), cut(30, 32, { kind: 'off_topic', active: false }), cut(45, 50), cut(25, 26, { active: false })]
  const boxes = cutBoxes(cuts, 10, 40, 300)
  assert.deepEqual(boxes.map(b => b.index), [0, 1, 2, 4])
  assert.deepEqual([boxes[0].x, boxes[0].w], [0, 20])
  assert.equal(boxes[1].w, CUT_MIN_PX)
  assert.deepEqual(boxes.map(b => b.proposal), [false, false, true, false])
  assert.deepEqual(boxes.map(b => b.active), [true, true, false, false])
  assert.deepEqual(cutBoxes(cuts, 10, 10, 300), [])
  assert.deepEqual(cutBoxes(cuts, 10, 40, 0), [])
  assert.deepEqual(cutBoxes(null, 10, 40, 300), [])
})

test('cutAt : coupe sous le doigt, sinon la plus proche dans la tolérance', () => {
  const boxes = cutBoxes([cut(12, 14), cut(20, 21), cut(21.5, 22)], 10, 40, 300)
  assert.equal(cutAt(boxes, 30, 8), 0)
  assert.equal(cutAt(boxes, 45, 8), 0)
  assert.equal(cutAt(boxes, 60, 8), null)
  assert.equal(cutAt(boxes, 112, 8), 1)
  assert.equal(cutAt(boxes, 113, 8), 2)
  assert.equal(cutAt([], 10, 8), null)
})
