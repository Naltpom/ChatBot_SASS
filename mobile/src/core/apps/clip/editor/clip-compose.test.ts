// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-compose.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip, Composition, Layer } from '../jobs/clip.ts'
import { FRAME_CASES } from './clip-compose.cases.ts'
import {
  OUT_H, OUT_W, TRACK_NOTE, borderShape, boxDrawn, centerX, compositionFrame, cropBox, drawBox, effectAt, fitSrc,
  followScale, lassoLayer, moveBox, newLayer, resizeBox, roundRadius, screenFrame, srcAspect, srcAt, takenPx, trackAt,
  trackCenter, trackPatch, windowOf, type Rect,
} from './clip-compose.ts'

const near = (a: number, b: number, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} ≠ ${b}`)
const nearRect = (a: Rect, b: Rect, eps = 1e-6) => a.forEach((v, i) => near(v, b[i], eps))
const defined = <T>(v: T | null | undefined): T => { assert.ok(v != null); return v }

const layer = (p: Partial<Layer> = {}): Layer => ({
  id: 'l1', name: 'Calque 1', src: { x: 0.25, y: 0.25, w: 0.5, h: 0.5 }, dst: { x: 0, y: 0, w: 1, h: 0.5 }, shape: 'rect',
  border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut', ...p,
})
const comp = (layers: Layer[], bg: Composition['background']['type'] = 'color'): Composition =>
  ({ template: 'custom', background: { type: bg, color: '#112233' }, layers })

test('trackAt : 3 valeurs interpolées, constantes avant et après', () => {
  const pts = [[10, 0.2, 0.4], [20, 0.6, 0.8]]
  assert.deepEqual(trackAt(pts, 5), [10, 0.2, 0.4])
  assert.deepEqual(trackAt(pts, 25), [20, 0.6, 0.8])
  const mid = trackAt(pts, 15)
  assert.ok(mid)
  near(mid[0], 15); near(mid[1], 0.4); near(mid[2], 0.6)
  assert.deepEqual(trackCenter(pts, 25), [0.6, 0.8])
  assert.equal(trackAt([], 3), null)
})

test('trackAt : 5 valeurs (taille suivie) interpolées', () => {
  const pts = [[0, 0.5, 0.5, 0.1, 0.2], [10, 0.5, 0.5, 0.3, 0.4]]
  const p = trackAt(pts, 5)
  assert.ok(p)
  near(p[3], 0.2); near(p[4], 0.3)
  assert.deepEqual(trackAt(pts, -1), pts[0])
  assert.deepEqual(trackAt(pts, 99), pts[1])
})

test('followScale borné à [0,25 ; 4], 1 sans suivi de taille', () => {
  const big = layer({ follow_size: true, track: { t: 0, points: [[0, 0.5, 0.5, 0.1, 0.1], [10, 0.5, 0.5, 1, 1]] } })
  assert.equal(followScale(big, 10), 4)
  const small = layer({ follow_size: true, track: { t: 10, points: [[0, 0.5, 0.5, 0.01, 0.01], [10, 0.5, 0.5, 1, 1]] } })
  assert.equal(followScale(small, 0), 0.25)
  near(followScale(big, 0), 1)
  assert.equal(followScale({ ...big, follow_size: false }, 10), 1)
  assert.equal(followScale(layer({ follow_size: true, track: { t: 0, points: [[0, 0.5, 0.5]] } }), 0), 1)
})

test('takenPx : forme de la place, zoom, gardée dans l’image', () => {
  const [x, y, w, h] = takenPx(layer(), 0, 1920, 1080)
  near(w / h, (1 * OUT_W) / (0.5 * OUT_H))
  assert.ok(x >= 0 && y >= 0 && x + w <= 1920 && y + h <= 1080)
  const [, , zw] = takenPx(layer({ zoom: 2 }), 0, 1920, 1080)
  near(zw, w / 2)
  const [, , zmin] = takenPx(layer({ zoom: 0.1 }), 0, 1920, 1080)
  const [, , zhalf] = takenPx(layer({ zoom: 0.5 }), 0, 1920, 1080)
  near(zmin, zhalf)
  const edge = layer({ track: { t: 0, points: [[0, 0.99, 0.99]] } })
  const [ex, ey, ew, eh] = takenPx(edge, 0, 1920, 1080)
  near(ex + ew, 1920); near(ey + eh, 1080)
  const huge = takenPx(layer({ zoom: 0.5, src: { x: 0, y: 0, w: 1, h: 1 } }), 0, 1920, 1080)
  assert.ok(huge[2] <= 1920 + 1e-9 && huge[3] <= 1080 + 1e-9)
})

test('srcAt suit le centre, gardé dans l’image', () => {
  const l = layer({ src: { x: 0, y: 0, w: 0.2, h: 0.2 }, track: { t: 0, points: [[0, 0.95, 0.5]] } })
  assert.deepEqual(srcAt(l, 0), { x: 0.8, y: 0.4, w: 0.2, h: 0.2 })
  assert.deepEqual(srcAt(layer(), 0), layer().src)
})

test('windowOf : bornes dans le moment, fenêtre vide → tout le moment', () => {
  assert.deepEqual(windowOf(layer(), 10), [0, 10])
  assert.deepEqual(windowOf(layer({ start: 2, end: 50 }), 10), [2, 10])
  assert.deepEqual(windowOf(layer({ start: 6, end: 4 }), 10), [0, 10])
})

test('effectAt : net, fondu, glissé, rebond à l’entrée et à la sortie', () => {
  const w = { start: 2, end: 8 }
  assert.equal(effectAt(layer(w), 1, 10), null)
  assert.equal(effectAt(layer(w), 9, 10), null)
  assert.deepEqual(effectAt(layer(w), 5, 10), { alpha: 1, scale: 1, dy: 0 })
  const fade = layer({ ...w, enter: 'fade', exit: 'fade' })
  near(defined(effectAt(fade, 2, 10)).alpha, 0)
  near(defined(effectAt(fade, 2.15, 10)).alpha, 0.5)
  near(defined(effectAt(fade, 7.85, 10)).alpha, 0.5)
  near(defined(effectAt(fade, 5, 10)).alpha, 1)
  const slide = layer({ ...w, enter: 'slide', exit: 'slide' })
  near(defined(effectAt(slide, 2, 10)).dy, 0.15)
  near(defined(effectAt(slide, 5, 10)).dy, 0)
  near(defined(effectAt(slide, 8, 10)).dy, 0.15)
  const pop = layer({ ...w, enter: 'pop', exit: 'pop' })
  near(defined(effectAt(pop, 2, 10)).scale, 0.6)
  near(defined(effectAt(pop, 2.195, 10)).scale, 1.08)
  near(defined(effectAt(pop, 5, 10)).scale, 1)
  near(defined(effectAt(pop, 8, 10)).scale, 0.6)
  near(defined(effectAt(pop, 7.9, 10)).scale, 0.8)
})

test('srcAspect et fitSrc : zone à la forme de sa place, dans l’image', () => {
  const dst = { x: 0, y: 0, w: 1, h: 0.4 }
  const a = srcAspect(dst, 16 / 9)
  const f = fitSrc({ x: 0.9, y: 0.1, w: 0.3, h: 0.3 }, dst, 16 / 9)
  near(f.w / f.h, a, 0.01)
  assert.ok(f.x + f.w <= 1 + 1e-9 && f.y >= 0)
})

test('newLayer : id injecté, place centrée à la forme de la zone', () => {
  const l = newLayer({ x: 0.1, y: 0.1, w: 0.2, h: 0.2 }, 16 / 9, 3, 'lx')
  assert.equal(l.id, 'lx')
  assert.equal(l.name, 'Calque 3')
  near((l.dst.w * OUT_W) / (l.dst.h * OUT_H), 0.2 * 16 / 9 / 0.2, 0.01)
  near(l.dst.x + l.dst.w / 2, 0.5, 0.001)
  assert.match(newLayer({ x: 0, y: 0, w: 0.5, h: 0.5 }, 1, 1).id, /^l[0-9a-z]+$/)
})

test('lassoLayer : trop court ou trop petit → null ; sinon forme libre en parts de la place', () => {
  assert.equal(lassoLayer([[0, 0], [0.1, 0.1]], 16 / 9, 1), null)
  const tiny: [number, number][] = [[0.5, 0.5], [0.51, 0.5], [0.52, 0.51], [0.51, 0.52], [0.5, 0.52], [0.5, 0.51]]
  assert.equal(lassoLayer(tiny, 16 / 9, 1), null)
  const pts: [number, number][] = [[0.2, 0.2], [0.4, 0.2], [0.6, 0.3], [0.6, 0.6], [0.3, 0.6], [0.2, 0.4]]
  const l = lassoLayer(pts, 16 / 9, 2, 'lz')
  assert.ok(l)
  assert.equal(l.id, 'lz')
  assert.equal(l.shape, 'free')
  assert.equal(l.name, 'Détourage 2')
  assert.deepEqual(l.src, { x: 0.2, y: 0.2, w: 0.4, h: 0.4 })
  assert.deepEqual(l.path?.[0], [0, 0])
  assert.deepEqual(l.path?.[3], [1, 1])
  const many = Array.from({ length: 600 }, (_, i) => [0.5 + 0.3 * Math.cos(i / 100), 0.5 + 0.3 * Math.sin(i / 100)] as [number, number])
  const big = lassoLayer(many, 1, 1)
  assert.ok(big?.path)
  assert.ok(big.path.length <= 120)
})

test('trackPatch : fenêtre courte → calque montré là, rebond et fondu ; phrase sur son modèle', () => {
  const clip = { start: 10, end: 40 }
  const box = { x: 0.1, y: 0.1, w: 0.2, h: 0.2 }
  const [p, msg] = trackPatch(layer(), { points: [[12, 0.5, 0.5, 0.1, 0.1]], window: [12, 20], quality: 0.8 }, 12.345, box, clip)
  assert.equal(p.start, 2); assert.equal(p.end, 10)
  assert.equal(p.enter, 'pop'); assert.equal(p.exit, 'fade')
  assert.equal(p.follow_size, true)
  assert.equal(p.track?.t, 12.35)
  assert.equal(msg, 'Élément suivi (fiabilité 80 %), visible de 0:02.0 à 0:10.0 : le calque n’apparaît que là.')
  const [q, whole] = trackPatch(layer({ start: 1 }), { points: [[12, 0.5, 0.5]], window: [12, 20] }, 12, box, clip)
  assert.equal(q.start, undefined)
  assert.equal(q.follow_size, false)
  assert.equal(whole, TRACK_NOTE.whole)
  const [, wq] = trackPatch(layer(), { points: [[12, 0.5, 0.5]], window: null, quality: 0.5 }, 12, box, clip)
  assert.equal(wq, 'Élément suivi sur tout le moment (fiabilité 50 %).')
  const [, nw] = trackPatch(layer(), { points: [[12, 0.5, 0.5]], window: [11, 15] }, 12, box, clip)
  assert.equal(nw, 'Élément suivi, visible de 0:01.0 à 0:05.0 : le calque n’apparaît que là.')
})

test('centerX et cropBox', () => {
  assert.equal(centerX(null), 0.5)
  assert.equal(centerX({ layout: 'fixed', crop_x: 0.3 }), 0.3)
  assert.equal(centerX({ layout: 'fixed' }), 0.5)
  assert.equal(centerX({ layout: 'track', target: { t: 0, x: 0.8, y: 0.5 } }), 0.8)
  assert.equal(centerX({ layout: 'left' }), 0.3)
  assert.equal(centerX({ layout: 'right' }), 0.7)
  assert.equal(centerX({ layout: 'auto' }), 0.5)
  const b = cropBox({ layout: 'fixed', crop_x: 0 }, 16 / 9)
  near(b.w, 0.31640625); near(b.x, 0); assert.equal(b.h, 1)
  const r = cropBox({ layout: 'fixed', crop_x: 1 }, 16 / 9)
  near(r.x + r.w, 1)
})

test('compositionFrame : fonds couleur, image nette et flou', () => {
  const W = 360, H = 640
  const c = compositionFrame(comp([], 'color'), 0, 0, 10, 1920, 1080, W, H)
  assert.deepEqual(c.background, { kind: 'color', color: '#112233' })
  assert.equal(c.video, null)
  const f = compositionFrame(comp([], 'fill'), 0, 0, 10, 1920, 1080, W, H)
  assert.equal(f.background?.kind, 'video')
  if (f.background?.kind !== 'video') return
  assert.equal(f.background.blur, 0); assert.equal(f.background.brightness, 1)
  const k = H / 1080
  nearRect(f.background.dst, [(W - 1920 * k) / 2, 0, 1920 * k, H])
  const b = compositionFrame(comp([], 'blur'), 0, 0, 10, 1920, 1080, W, H).background
  assert.ok(b?.kind === 'video' && b.blur === 10 && b.brightness === 0.93)
})

test('compositionFrame : formes, bord, zoom, suivi, calque hors fenêtre absent', () => {
  const W = 360, H = 640
  const layers = [
    layer({ id: 'a', shape: 'rect' }),
    layer({ id: 'b', shape: 'round', border: true, border_color: '#ff0000' }),
    layer({ id: 'c', shape: 'circle', zoom: 0.5 }),
    layer({ id: 'd', shape: 'free', path: [[0, 0], [1, 0], [0.5, 1]], zoom: 4 }),
    layer({ id: 'e', shape: 'free' }),
    layer({ id: 'f', start: 5, end: 8 }),
    layer({ id: 'g', track: { t: 0, points: [[0, 0.2, 0.3], [10, 0.6, 0.7]] } }),
  ]
  const fr = compositionFrame(comp(layers), 12, 10, 10, 1920, 1080, W, H)
  assert.deepEqual(fr.layers.map(l => l.id), ['a', 'b', 'c', 'd', 'e', 'g'])
  const by = Object.fromEntries(fr.layers.map(l => [l.id, l]))
  nearRect(by.a.dst, [0, 0, W, H / 2])
  assert.equal(by.a.radius, 0)
  assert.equal(by.b.radius, roundRadius(W, H / 2))
  assert.equal(by.b.border, '#ff0000')
  near(by.b.borderWidth, 6 * W / OUT_W)
  const bs = borderShape(by.b)
  nearRect(bs.rect, [by.b.borderWidth / 2, by.b.borderWidth / 2, W - by.b.borderWidth, H / 2 - by.b.borderWidth])
  assert.equal(by.c.border, null)
  near(by.c.src[2], by.a.src[2] * 2)
  near(by.d.src[2], by.a.src[2] / 4)
  assert.deepEqual(by.d.path, [[0, 0], [1, 0], [0.5, 1]])
  assert.equal(by.e.path, null)
  const g = takenPx(layers[6], 12, 1920, 1080)
  nearRect(by.g.src, g)
  near(by.g.src[0] + by.g.src[2] / 2, 0.6 * 1920)
  const inWindow = compositionFrame(comp(layers), 16, 10, 10, 1920, 1080, W, H)
  assert.ok(inWindow.layers.some(l => l.id === 'f'))
})

test('compositionFrame : effet appliqué à la place (rebond autour du centre, glissé, fondu à 0 absent)', () => {
  const W = 360, H = 640
  const l = layer({ start: 0, end: 10, enter: 'pop' })
  const [fx] = compositionFrame(comp([l]), 0, 0, 10, 1920, 1080, W, H).layers
  near(fx.scale, 0.6)
  nearRect(fx.dst, [W * 0.2, H * 0.25 - H * 0.15, W * 0.6, H * 0.3])
  const [sl] = compositionFrame(comp([layer({ enter: 'slide' })]), 0, 0, 10, 1920, 1080, W, H).layers
  near(sl.dy, 0.15 * H); near(sl.dst[1], 0.15 * H)
  assert.equal(compositionFrame(comp([layer({ enter: 'fade' })]), 0, 0, 10, 1920, 1080, W, H).layers.length, 0)
  const freeBorder = { ...fx, shape: 'free' as const, path: [[0, 0], [1, 0], [0, 1]] as [number, number][], borderWidth: 2 }
  assert.deepEqual(borderShape(freeBorder).rect, fx.dst)
})

test('screenFrame : les 5 cas de référence', () => {
  const W = 360, H = 640
  const plans = Object.fromEntries(FRAME_CASES.map(c => [c.name, screenFrame(c.clip, c.abs, c.vw, c.vh, W, H)]))
  assert.equal(FRAME_CASES.length, 5)

  const face = plans['Visage centré']
  assert.equal(face.background, null)
  nearRect(defined(face.video).src, [(1920 - 607.5) / 2, 0, 607.5, 1080])
  nearRect(defined(face.video).dst, [0, 0, W, H])

  const fixed = plans['Fixe à crop_x 0,3']
  nearRect(defined(fixed.video).src, [0.3 * 1920 - 607.5 / 2, 0, 607.5, 1080])

  const blur = plans['Flou sur source horizontale']
  assert.ok(blur.background?.kind === 'video' && blur.background.blur === 12 && blur.background.brightness === 0.8)
  if (blur.background?.kind === 'video') nearRect(blur.background.dst, [-H * 0.4, 0, H * 16 / 9, H])
  nearRect(defined(blur.video).dst, [0, (H - W * 9 / 16) / 2, W, W * 9 / 16])
  assert.equal(blur.layers.length, 0)

  const cam = plans['Calques facecam_haut avec suivi']
  assert.equal(cam.video, null)
  assert.deepEqual(cam.background, { kind: 'color', color: '#000000' })
  assert.deepEqual(cam.layers.map(l => l.id), ['l1', 'l2'])
  nearRect(cam.layers[0].dst, [0, 0.4 * H, W, 0.6 * H])
  nearRect(cam.layers[1].dst, [0, 0, W, 0.4 * H])
  const head = cam.layers[1].src
  near(head[0] + head[2] / 2, 0.785 * 1920)
  near(head[1] + head[3] / 2, 0.2275 * 1080)

  const lasso = plans['Main levée avec bordure et rebond']
  assert.equal(lasso.background?.kind, 'video')
  const [l] = lasso.layers
  assert.equal(l.shape, 'free')
  assert.equal(l.path?.length, 6)
  assert.equal(l.border, '#ffcc00')
  assert.ok(l.scale > 0.6 && l.scale < 1)
  near(l.dst[0] + l.dst[2] / 2, 0.5 * W)
})

test('screenFrame : source verticale → vidéo entière sur fond flou ; compose sans composition → recadrage', () => {
  const clip: Clip = { ...FRAME_CASES[0].clip, layout: 'auto' }
  const v = screenFrame(clip, 12, 1080, 1920, 360, 640)
  assert.equal(v.background?.kind, 'video')
  nearRect(defined(v.video).dst, [0, 0, 360, 640])
  const c = screenFrame({ ...clip, layout: 'compose', composition: null }, 12, 1920, 1080, 360, 640)
  assert.equal(c.background, null)
  assert.ok(c.video)
})

test('moveBox, resizeBox, drawBox : dans l’image, 0,04 au moins, proportions', () => {
  const b = { x: 0.5, y: 0.5, w: 0.3, h: 0.3 }
  assert.deepEqual(moveBox(b, 0.5, -0.9), { x: 0.7, y: 0, w: 0.3, h: 0.3 })
  assert.deepEqual(resizeBox(b, -1, -1), { x: 0.5, y: 0.5, w: 0.04, h: 0.04 })
  assert.deepEqual(resizeBox(b, 1, 1), { x: 0.5, y: 0.5, w: 0.5, h: 0.5 })
  const a = resizeBox(b, 0.1, 0, 2)
  near(a.w / a.h, 2, 0.01); assert.ok(a.x + a.w <= 1 && a.y + a.h <= 1)
  const big = resizeBox({ x: 0.2, y: 0.8, w: 0.2, h: 0.1 }, 1, 1, 2)
  assert.ok(big.y + big.h <= 1 + 1e-9 && big.x + big.w <= 1 + 1e-9)
  near(big.w / big.h, 2, 0.01)
  assert.equal(resizeBox(b, -1, -1, 1).w, 0.04)
  assert.deepEqual(drawBox(0.6, 0.7, 0.2, 0.1), { x: 0.2, y: 0.1, w: 0.4, h: 0.6 })
  assert.deepEqual(drawBox(-0.2, 0.5, 1.4, 0.5), { x: 0, y: 0.5, w: 1, h: 0 })
  assert.equal(boxDrawn(drawBox(0.1, 0.1, 0.12, 0.5)), false)
  assert.equal(boxDrawn(drawBox(0.1, 0.1, 0.2, 0.5)), true)
})
