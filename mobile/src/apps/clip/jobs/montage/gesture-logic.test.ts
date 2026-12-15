import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  EMPTY_COMPOSITION, addLayer, boxPx, candidateLayer, cropXAt, deltaFrac, movedSrc, parseSeconds, patchLayer, placedDst,
  relNow, removeLayer, resultTarget, shiftLayer, targetAt, toFrac,
} from './gesture-logic.ts'
import type { Composition, Layer } from '../../../../core/apps/clip/jobs/clip.ts'

const layer = (o: Partial<Layer> = {}): Layer => ({
  id: 'l1', name: 'Calque 1', src: { x: 0.2, y: 0.2, w: 0.2, h: 0.4 }, dst: { x: 0, y: 0, w: 1, h: 0.5 }, shape: 'round',
  border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut', ...o,
})
const comp = (...ids: string[]): Composition => ({ ...EMPTY_COMPOSITION, layers: ids.map(id => layer({ id, name: id })) })

test('toFrac : point touché en parts de l’image, gardé dedans', () => {
  assert.deepEqual(toFrac(90, 40, { w: 360, h: 160 }), [0.25, 0.25])
  assert.deepEqual(toFrac(-10, 400, { w: 360, h: 160 }), [0, 1])
  assert.deepEqual(toFrac(10, 10, { w: 0, h: 0 }), [0, 0])
})

test('deltaFrac et boxPx : aller et retour entre points et parts', () => {
  assert.deepEqual(deltaFrac(36, -16, { w: 360, h: 160 }), [0.1, -0.1])
  assert.deepEqual(boxPx({ x: 0.5, y: 0.25, w: 0.25, h: 0.5 }, { w: 360, h: 160 }), { left: 180, top: 40, width: 90, height: 80 })
})

test('cropXAt : centre du cadre fixe au millième, dans l’image', () => {
  assert.equal(cropXAt(0.12345), 0.123)
  assert.equal(cropXAt(1.4), 1)
})

test('targetAt : cible au centième de seconde, taille fixe', () => {
  assert.deepEqual(targetAt(12.3456, 0.4, 0.6), { t: 12.35, x: 0.4, y: 0.6, w: 0.18, h: 0.3 })
})

test('relNow : « ici » au dixième, borné au moment', () => {
  assert.equal(relNow(12.34, { start: 10, end: 20 }), 2.3)
  assert.equal(relNow(5, { start: 10, end: 20 }), 0)
  assert.equal(relNow(25, { start: 10, end: 20 }), 10)
})

test('movedSrc : zone fixe remplacée ; zone suivie décale tous les points d’autant', () => {
  const box = { x: 0.3, y: 0.1, w: 0.2, h: 0.4 }
  assert.deepEqual(movedSrc(layer(), box, 0).src, box)
  const tracked = layer({ track: { t: 10, points: [[10, 0.3, 0.4], [12, 0.5, 0.4, 0.2, 0.3]] } })
  const out = movedSrc(tracked, { x: 0.3, y: 0.3, w: 0.2, h: 0.4 }, 10)
  assert.ok(out.track)
  const pts = out.track.points
  assert.ok(Math.abs(pts[0][1] - 0.4) < 1e-9 && Math.abs(pts[0][2] - 0.5) < 1e-9)
  assert.ok(Math.abs(pts[1][1] - 0.6) < 1e-9 && Math.abs(pts[1][2] - 0.5) < 1e-9)
  assert.deepEqual(pts[1].slice(3), [0.2, 0.3])
  assert.equal(pts[1][0], 12)
})

test('placedDst : la zone prise prend la forme de la place, sauf si elle est suivie', () => {
  const dst = { x: 0, y: 0, w: 1, h: 0.25 }
  const fixed = placedDst(layer(), dst, 16 / 9)
  assert.deepEqual(fixed.dst, dst)
  assert.notDeepEqual(fixed.src, layer().src)
  const tracked = layer({ track: { t: 1, points: [[1, 0.5, 0.5]] } })
  assert.deepEqual(placedDst(tracked, dst, 16 / 9).src, tracked.src)
})

test('pile des calques : ajout, modification, ordre et suppression', () => {
  const c = comp('a', 'b', 'c')
  assert.deepEqual(shiftLayer(c, 'a', 1)?.layers.map(l => l.id), ['b', 'a', 'c'])
  assert.deepEqual(shiftLayer(c, 'c', -1)?.layers.map(l => l.id), ['a', 'c', 'b'])
  assert.equal(shiftLayer(c, 'c', 1), null)
  assert.equal(shiftLayer(c, 'a', -1), null)
  assert.deepEqual(removeLayer(c, 'b').layers.map(l => l.id), ['a', 'c'])
  assert.equal(patchLayer(c, 'b', { name: 'Tête' }).layers[1].name, 'Tête')
  assert.deepEqual(addLayer(null, layer({ id: 'z' })).layers.map(l => l.id), ['z'])
  assert.equal(addLayer(null, layer()).background.type, 'blur')
})

test('candidateLayer : visage rond et bordé, autre élément arrondi', () => {
  const box = { x: 0.1, y: 0.1, w: 0.2, h: 0.3 }
  const face = candidateLayer({ kind: 'face', label: 'Visage', t: 12, box, score: 0.9 }, 16 / 9, 1, 'x')
  assert.equal(face.shape, 'circle'); assert.equal(face.border, true); assert.equal(face.name, 'Visage'); assert.deepEqual(face.src, box)
  const moto = candidateLayer({ kind: 'motion', label: 'Mouvement', t: 12, box, score: 0.5 }, 16 / 9, 2, 'y')
  assert.equal(moto.shape, 'round'); assert.equal(moto.border, false)
})

test('parseSeconds : virgule acceptée, borné au moment, vide ou texte → null', () => {
  assert.equal(parseSeconds('2,54', 30), 2.5)
  assert.equal(parseSeconds('45', 30), 30)
  assert.equal(parseSeconds('', 30), null)
  assert.equal(parseSeconds('abc', 30), null)
})

test('resultTarget : un résultat parti du clip A ne s’écrit pas sur le clip B, même avec un calque du même id', () => {
  const a = { id: 'a', composition: comp('l1', 'l2') }
  const b = { id: 'b', composition: comp('l1', 'l2') }
  assert.equal(resultTarget(a, 'a', 'l1'), a.composition)
  assert.equal(resultTarget(b, 'a', 'l1'), null)
  assert.equal(resultTarget(b, 'a'), null)
  assert.equal(resultTarget({ id: 'a', composition: comp('l2') }, 'a', 'l1'), null)
  assert.deepEqual(resultTarget({ id: 'a', composition: null }, 'a'), EMPTY_COMPOSITION)
})
