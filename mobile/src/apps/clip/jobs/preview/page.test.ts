// La page de l'aperçu (page.ts) réécrit à la main le calcul du plan d'image de core/apps/clip/editor/clip-compose.ts et les plages coupées
// par le dérush de core/apps/clip/editor/clip-derush.ts : elle est exécutée ici sur un faux canvas, son plan comme ses appels de dessin
// sont comparés à `screenFrame` (0,5 px près), ses plages coupées et ses sauts à `activeSpans` et `skipTarget`. Le plan
// de cadrage rendu : page-plan.test.ts.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import type { Clip, Cut, Derush } from '../../../../core/apps/clip/jobs/clip.ts'
import { FRAME_CASES } from '../../../../core/apps/clip/editor/clip-compose.cases.ts'
import { screenFrame, type Frame } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { activeSpans, changeSetting, derushPreset, skipTarget } from '../../../../core/apps/clip/editor/clip-derush.ts'
import { H, PX, W, base, compose, diff, drawnGaps, layer, pageOpener, type Call } from './page-harness.ts'

const openPage = pageOpener(vm.runInNewContext)
const checkDrawn = (name: string, calls: Call[], f: Frame) => assert.deepEqual(drawnGaps(name, calls, f), [], name)

type Case = { name: string; clip: Clip; abs: number; vw: number; vh: number }
const CASES: Case[] = [
  ...FRAME_CASES,
  { name: 'Centre', clip: base('a', { layout: 'center' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Gauche', clip: base('a', { layout: 'left' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Droite', clip: base('a', { layout: 'right' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fixe au bord (gardé dans l’image)', clip: base('a', { layout: 'fixed', crop_x: 0.98 }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fixe sans crop_x', clip: base('a', { layout: 'fixed' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Cible', clip: base('a', { layout: 'track', target: { t: 12, x: 0.66, y: 0.4 } }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Source 4:3', clip: base('a', { layout: 'auto' }), abs: 12, vw: 1440, vh: 1080 },
  { name: 'Source verticale', clip: base('a', { layout: 'auto' }), abs: 12, vw: 1080, vh: 1920 },
  { name: 'Calques sans composition', clip: base('a', { layout: 'compose' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fond couleur', clip: compose('b', [layer({})], { type: 'color', color: '#123456' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fond image', clip: compose('b', [layer({})], { type: 'fill', color: '#000000' }), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fond flou', clip: compose('b', [layer({})]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fond flou, source verticale', clip: compose('b', [layer({})]), abs: 12, vw: 1080, vh: 1920 },
  { name: 'Arrondi avec bord', clip: compose('b', [layer({ shape: 'round', border: true, border_color: '#ff0000' })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Rond avec bord', clip: compose('b', [layer({ shape: 'circle', border: true })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Carré avec bord sans couleur', clip: compose('b', [layer({ border: true, border_color: '' })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Libre sans contour', clip: compose('b', [layer({ shape: 'free', border: true })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Zoom 2', clip: compose('b', [layer({ zoom: 2 })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Zoom 0,5 (gardé dans l’image)', clip: compose('b', [layer({ zoom: 0.5, src: { x: 0, y: 0, w: 0.9, h: 0.9 } })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Zoom hors bornes', clip: compose('b', [layer({ zoom: 9 })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Calque caché hors de sa fenêtre', clip: compose('b', [layer({ start: 5, end: 8 })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Fenêtre inversée = tout le moment', clip: compose('b', [layer({ start: 8, end: 5 })]), abs: 12, vw: 1920, vh: 1080 },
  { name: 'Plusieurs calques dans l’ordre', abs: 14, vw: 1920, vh: 1080,
    clip: compose('b', [layer({ id: 'x' }), layer({ id: 'y', shape: 'circle', dst: { x: 0.6, y: 0.05, w: 0.35, h: 0.2 } })]) },
]

const SUIVI3 = [[10, 0.3, 0.3], [14, 0.5, 0.4], [20, 0.7, 0.6]]
// Tailles choisies pour passer par les deux bornes de la taille suivie (×4 et ×0,25).
const SUIVI5 = [[10, 0.5, 0.5, 0.9, 0.9], [14, 0.5, 0.4, 0.1, 0.2], [20, 0.7, 0.6, 0.05, 0.1], [30, 0.7, 0.6, 0.01, 0.02]]
for (const abs of [8, 10, 12.5, 14, 17, 25, 35]) {
  CASES.push({ name: `Suivi 3 valeurs à ${abs} s`, abs, vw: 1920, vh: 1080, clip: compose('t', [layer({ track: { t: 12, points: SUIVI3 } })]) })
  CASES.push({ name: `Suivi 5 valeurs à ${abs} s`, abs, vw: 1920, vh: 1080,
    clip: compose('t', [layer({ follow_size: true, src: { x: 0.4, y: 0.3, w: 0.05, h: 0.08 }, track: { t: 14, points: SUIVI5 } })]) })
  CASES.push({ name: `Suivi 5 valeurs sans taille suivie à ${abs} s`, abs, vw: 1920, vh: 1080,
    clip: compose('t', [layer({ follow_size: false, track: { t: 12, points: SUIVI5 } })]) })
}
const EFFECTS = ['cut', 'fade', 'slide', 'pop'] as const
for (const enter of EFFECTS) {
  for (const exit of EFFECTS) {
    for (const rel of [2, 2.05, 2.15, 2.25, 2.4, 6, 9.75, 9.85, 9.95, 10]) {
      CASES.push({ name: `Effet ${enter} / ${exit} à ${rel} s`, abs: 10 + rel, vw: 1920, vh: 1080,
        clip: compose('e', [layer({ start: 2, end: 10, enter, exit, shape: 'round', border: true })]) })
    }
  }
}

test('plan de la page = screenFrame sur chaque cas (0,5 px près)', () => {
  const page = openPage()
  for (const c of CASES) {
    const want = JSON.parse(JSON.stringify(screenFrame(c.clip, c.abs, c.vw, c.vh, W, H))) as Frame
    assert.deepEqual(diff(page.frameOf(c.clip, c.abs, c.vw, c.vh), want, PX, c.name), [], c.name)
  }
})

test('dessin de la page = plan de screenFrame sur chaque cas', () => {
  for (const c of CASES) {
    const page = openPage({ vw: c.vw, vh: c.vh })
    page.send({ type: 'state', clip: c.clip, mode: 'clip' })
    page.video.currentTime = c.abs
    page.calls.length = 0
    page.step()
    checkDrawn(c.name, page.calls, screenFrame(c.clip, c.abs, c.vw, c.vh, W, H))
  }
})

test('dessin sans roundRect (moteur ancien) : arrondi tracé par arcs', () => {
  const page = openPage()
  const c = compose('r', [layer({ shape: 'round' })])
  page.send({ type: 'state', clip: c, mode: 'clip' })
  page.video.currentTime = 12
  const ctx = page.canvas.getContext() as Record<string, unknown>
  delete ctx.roundRect
  page.calls.length = 0
  page.step()
  assert.equal(page.calls.filter(x => x.op === 'arcTo').length, 4)
  assert.equal(page.calls.filter(x => x.op === 'drawImage').length, 2)
})

test('lecture du début à la fin du moment, puis pause', () => {
  const page = openPage()
  const clip = base('p', { layout: 'auto' })
  page.send({ type: 'state', clip, mode: 'clip' })
  page.video.currentTime = 55
  page.send({ type: 'play' })
  assert.equal(page.video.currentTime, 10)
  assert.equal(page.video.paused, false)
  page.video.currentTime = 39.9
  page.step()
  assert.equal(page.video.paused, false)
  page.video.currentTime = 40.02
  page.step()
  assert.equal(page.video.paused, true)
  page.video.currentTime = 20
  page.send({ type: 'play' })
  assert.equal(page.video.currentTime, 20)
  page.send({ type: 'pause' })
  assert.equal(page.video.paused, true)
  page.send({ type: 'seek', t: 500 })
  assert.equal(page.video.currentTime, 120)
  page.send({ type: 'seek', t: -3 })
  assert.equal(page.video.currentTime, 0)
  page.send({ type: 'state', clip, mode: 'clip', t: 33 })
  assert.equal(page.video.currentTime, 33)
})

test('messages vers l’app : 10 par seconde au plus, images par seconde une fois par seconde de lecture', () => {
  const page = openPage()
  page.send({ type: 'state', clip: base('m', { end: 100 }), mode: 'clip' })
  page.video.currentTime = 10
  page.send({ type: 'play' })
  for (let i = 0; i < 180; i++) { page.video.currentTime += 1 / 60; page.step(1000 / 60) }
  const n = page.sent.length
  assert.ok(n >= 25 && n <= 30, `${n} messages en 3 s`)
  const fps = page.sent.filter(m => 'fps' in m)
  assert.ok(fps.length >= 2 && fps.length <= 3, `${fps.length} mesures`)
  for (const m of fps) assert.ok(Math.abs((m.fps as number) - 60) <= 1, `fps ${m.fps}`)
  const last = page.sent[n - 1]
  assert.equal(last.playing, true)
  assert.equal(last.ready, true)
  assert.equal(last.duration, 120)
  assert.equal(last.error, null)
  assert.ok(Math.abs((last.t as number) - 13) < 0.2)
})

test('à l’arrêt : rien n’est redessiné ni renvoyé tant que rien ne change', () => {
  const page = openPage()
  page.send({ type: 'state', clip: base('s', {}), mode: 'clip' })
  page.step()
  page.step(200)
  const sent = page.sent.length
  page.calls.length = 0
  for (let i = 0; i < 30; i++) page.step(200)
  assert.equal(page.calls.length, 0)
  assert.equal(page.sent.length, sent)
  page.send({ type: 'seek', t: 30 })
  page.step(200)
  assert.ok(page.calls.some(c => c.op === 'drawImage'))
  assert.equal(page.sent.length, sent + 1)
})

test('mode source : image entière, sa place est renvoyée', () => {
  const page = openPage({ innerWidth: 320, innerHeight: 240 })
  page.send({ type: 'state', clip: base('s', {}), mode: 'source' })
  assert.deepEqual([page.canvas.width, page.canvas.height], [640, 480])
  page.calls.length = 0
  page.step()
  const img = page.calls.filter(c => c.op === 'drawImage')
  assert.equal(img.length, 1)
  assert.deepEqual(diff(img[0].args, [0, 0, 1920, 1080, 0, 60, 640, 360], 1e-9), [])
  page.step(200)
  const m = page.sent.at(-1)
  assert.deepEqual(diff(m.image, { x: 0, y: 0.125, w: 1, h: 0.75 }, 1e-9), [])
  page.send({ type: 'state', clip: base('s', {}), mode: 'clip' })
  assert.deepEqual([page.canvas.width, page.canvas.height], [W, H])
  page.step(200)
  assert.equal('image' in page.sent.at(-1), false)
})

test('chargement : adresse posée, rechargée au même instant après une nouvelle session, erreur renvoyée', () => {
  const page = openPage()
  page.video.readyState = 0
  page.send({ type: 'load', src: '/api/cm/admin/proto-cut/jobs/20261204-141530-a1b2c3/proxy.mp4' })
  assert.equal(page.video.src, '/api/cm/admin/proto-cut/jobs/20261204-141530-a1b2c3/proxy.mp4')
  assert.equal(page.video.loads, 1)
  page.video.error = { code: 4 }
  page.fire('error')
  page.step(200)
  assert.equal(page.sent.at(-1).error, 'media:4')
  page.video.readyState = 4
  page.video.error = null
  page.video.currentTime = 21
  page.video.paused = false
  page.send({ type: 'load', src: '/api/cm/admin/proto-cut/jobs/20261204-141530-a1b2c3/proxy.mp4' })
  assert.equal(page.video.loads, 2)
  page.video.currentTime = 0
  page.video.paused = true
  page.fire('loadedmetadata')
  assert.equal(page.video.currentTime, 21)
  assert.equal(page.video.paused, false)
  page.step(200)
  assert.equal(page.sent.at(-1).error, null)
  page.send({ type: 'load', src: '' })
  assert.equal(page.video.loads, 2)
})

test('premier chargement : la vidéo se place au début du moment', () => {
  const page = openPage()
  page.video.readyState = 0
  page.send({ type: 'state', clip: base('d', { start: 18, end: 30 }), mode: 'clip' })
  page.send({ type: 'load', src: '/p.mp4' })
  page.fire('loadedmetadata')
  assert.equal(page.video.currentTime, 18)
})

test('messages inattendus ignorés', () => {
  const page = openPage()
  for (const m of [null, 3, 'play', { type: 'inconnu' }, { type: 'seek', t: 'x' }, { type: 'seek' }]) page.send(m)
  assert.equal(page.video.currentTime, 0)
  assert.equal(page.video.paused, true)
})

const cut = (start: number, end: number, o: Partial<Cut> = {}): Cut => ({ start, end, kind: 'silence', reason: '', active: true, ...o })
const derushed = (cuts: Cut[], derush: Derush = derushPreset('normal')) => base('d', { start: 10, end: 40, derush, cuts })
const CUTS = [
  cut(12, 13), cut(20, 22, { active: false }), cut(25, 27, { kind: 'off_topic', active: false }), cut(30, 31, { kind: 'filler' }),
  cut(30.5, 32, { kind: 'false_start' }), cut(8, 10.5), cut(33, 33.01), cut(35, 36, { kind: 'off_topic', active: true }),
]
const SPAN_CASES: [string, Clip][] = [
  ['coupes mêlées', derushed(CUTS)],
  ['rythme personnalisé', derushed(CUTS, changeSetting(derushPreset('light'), { silence_min: 0.45 }))],
  ['rythme Aucun : coupes gardées, rien de coupé', derushed(CUTS, { rhythm: 'none' })],
  ['sans dérush', base('d', { cuts: CUTS })],
  ['dérush sans coupes', base('d', { derush: derushPreset('nervous') })],
  ['coupe jusqu’au-delà de la fin', derushed([cut(38, 45), cut(36, 38.5)])],
  ['coupes dans le désordre', derushed([cut(30, 31), cut(14, 15), cut(14.5, 14.8)])],
]

test('plages coupées de la page = activeSpans sur chaque cas', () => {
  const page = openPage()
  for (const [name, clip] of SPAN_CASES) assert.deepEqual(diff(page.spansOf(clip), activeSpans(clip), 1e-9, name), [], name)
})

test('lecture d’un moment dérushé : chaque instant reprend où skipTarget le dit', () => {
  for (const [name, clip] of SPAN_CASES.filter(([n]) => !n.includes('fin'))) {
    const spans = activeSpans(clip)
    const page = openPage()
    page.send({ type: 'state', clip, mode: 'clip' })
    page.send({ type: 'play' })
    for (let at = 10; at < 39.9; at += 0.05) {
      page.video.currentTime = at
      page.step()
      assert.equal(page.video.currentTime, skipTarget(at, spans) ?? at, `${name} à ${at.toFixed(2)} s`)
      assert.equal(page.video.paused, false, `${name} à ${at.toFixed(2)} s`)
    }
  }
})

test('lecture d’un moment dérushé : jamais une image dans une coupe active, pause à la fin', () => {
  const clip = derushed([...CUTS, cut(38, 45)])
  const spans = activeSpans(clip)
  const page = openPage()
  page.send({ type: 'state', clip, mode: 'clip' })
  page.video.currentTime = 10
  page.send({ type: 'play' })
  let jumps = 0
  while (!page.video.paused) {
    const before = page.video.currentTime + 1 / 60
    page.video.currentTime = before
    page.step(1000 / 60)
    if (page.video.currentTime !== before) jumps++
    const inside = spans.find(([a, b]) => page.video.currentTime >= a && page.video.currentTime < b - 0.02)
    assert.equal(inside, undefined, `dans une coupe à ${page.video.currentTime}`)
  }
  assert.ok(jumps >= 3, `${jumps} sauts`)
  assert.equal(page.video.currentTime, 40)
})

test('à l’arrêt ou hors d’un moment lu, une coupe n’est pas sautée', () => {
  const page = openPage()
  page.send({ type: 'state', clip: derushed(CUTS), mode: 'clip' })
  page.send({ type: 'seek', t: 12.5 })
  page.step()
  assert.equal(page.video.currentTime, 12.5)
  page.video.paused = false
  page.step()
  assert.equal(page.video.currentTime, 12.5)
})
