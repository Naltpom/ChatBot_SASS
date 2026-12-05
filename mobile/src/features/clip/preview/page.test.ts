// La page de l'aperçu (page.ts) réécrit à la main le calcul du plan d'image de core/clip-compose.ts et les plages coupées
// par le dérush de core/clip-derush.ts : elle est exécutée ici sur un faux canvas, son plan comme ses appels de dessin
// sont comparés à `screenFrame` (0,5 px près), ses plages coupées et ses sauts à `activeSpans` et `skipTarget`.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import type { Clip, Composition, Cut, Derush, Layer } from '../../../core/clip.ts'
import { FRAME_CASES } from '../../../core/clip-compose.cases.ts'
import { borderShape, screenFrame, type Frame, type Rect } from '../../../core/clip-compose.ts'
import { activeSpans, changeSetting, derushPreset, skipTarget } from '../../../core/clip-derush.ts'
import { PREVIEW_HTML } from './page.ts'

const W = 360, H = 640
const PX = 0.5

const scriptTag = /<script>([\s\S]*)<\/script>/.exec(PREVIEW_HTML)
assert.ok(scriptTag)
const script = scriptTag[1]

type Call = { op: string; args: number[]; state: Record<string, unknown> }

/** Page exécutée dans un contexte isolé : faux canvas qui enregistre les appels, fausse vidéo, horloge à la main. */
function openPage(o: { vw?: number; vh?: number; innerWidth?: number; innerHeight?: number } = {}) {
  const calls: Call[] = []
  const state: Record<string, unknown> = { filter: 'none', globalAlpha: 1, fillStyle: '#000', strokeStyle: '#000', lineWidth: 1 }
  const stack: Record<string, unknown>[] = []
  const rec = (op: string) => (...args: unknown[]) => { calls.push({ op, args: args.filter(a => typeof a === 'number') as number[], state: { ...state } }) }
  const ctx: Record<string, unknown> = {
    save: () => { stack.push({ ...state }) },
    restore: () => { Object.assign(state, stack.pop()) },
    beginPath: rec('beginPath'), moveTo: rec('moveTo'), lineTo: rec('lineTo'), closePath: rec('closePath'), rect: rec('rect'),
    ellipse: rec('ellipse'), roundRect: rec('roundRect'), arcTo: rec('arcTo'), clip: rec('clip'), stroke: rec('stroke'),
    fillRect: rec('fillRect'), drawImage: rec('drawImage'),
  }
  for (const k of Object.keys(state)) Object.defineProperty(ctx, k, { get: () => state[k], set: v => { state[k] = v } })
  const canvas = { width: W, height: H, getContext: () => ctx }
  const listeners: Record<string, (() => void)[]> = {}
  const video = {
    readyState: 4, videoWidth: o.vw ?? 1920, videoHeight: o.vh ?? 1080, currentTime: 0, duration: 120, paused: true, ended: false,
    error: null as { code: number } | null, src: '', loads: 0,
    addEventListener: (type: string, fn: () => void) => { (listeners[type] ||= []).push(fn) },
    play() { this.paused = false; return Promise.resolve() },
    pause() { this.paused = true },
    load() { this.loads++ },
  }
  const sent: Record<string, unknown>[] = []
  let frame: (() => void) | null = null
  const clock = { now: 0 }
  const sandbox: Record<string, unknown> = {
    document: { getElementById: (id: string) => (id === 'c' ? canvas : video) },
    requestAnimationFrame: (fn: () => void) => { frame = fn; return 1 },
    performance: { now: () => clock.now },
    ReactNativeWebView: { postMessage: (s: string) => sent.push(JSON.parse(s)) },
    innerWidth: o.innerWidth ?? W, innerHeight: o.innerHeight ?? H,
    addEventListener: () => {},
  }
  sandbox.window = sandbox
  vm.runInNewContext(script, sandbox)
  const win = sandbox as {
    __cm(m: unknown): void; __frame(clip: Clip, abs: number, vw: number, vh: number, W: number, H: number): Frame
    __spans(clip: Clip): [number, number][]
  }
  return {
    calls, video, canvas, sent, clock,
    send: (m: unknown) => win.__cm(JSON.parse(JSON.stringify(m))),
    frameOf: (clip: Clip, abs: number, vw: number, vh: number) => JSON.parse(JSON.stringify(win.__frame(clip, abs, vw, vh, W, H))) as Frame,
    spansOf: (clip: Clip) => JSON.parse(JSON.stringify(win.__spans(JSON.parse(JSON.stringify(clip))))) as [number, number][],
    fire: (type: string) => (listeners[type] || []).forEach(fn => fn()),
    step(ms = 16) { clock.now += ms; const f = frame; frame = null; f?.() },
  }
}

/** Compare deux valeurs, nombres à `tol` près ; rend la liste des écarts. */
function diff(a: unknown, b: unknown, tol: number, path = ''): string[] {
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) <= tol ? [] : [`${path} : ${a} ≠ ${b}`]
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) return [`${path} : longueur ${a.length} ≠ ${b.length}`]
    return a.flatMap((x, i) => diff(x, b[i], tol, `${path}[${i}]`))
  }
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    const keys = new Set([...Object.keys(a), ...Object.keys(b)])
    return [...keys].flatMap(k => diff((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k], tol, `${path}.${k}`))
  }
  return a === b ? [] : [`${path} : ${JSON.stringify(a)} ≠ ${JSON.stringify(b)}`]
}

const filterOf = (blur: number, brightness: number) =>
  [blur > 0 ? `blur(${blur}px)` : '', brightness !== 1 ? `brightness(${brightness})` : ''].filter(Boolean).join(' ') || 'none'

function shapeOps(shape: string, path: [number, number][] | null, r: Rect, radius: number): Omit<Call, 'state'>[] {
  const [x, y, w, h] = r
  if (shape === 'free' && path) {
    return [...path.map(([px, py], i) => ({ op: i ? 'lineTo' : 'moveTo', args: [x + px * w, y + py * h] })), { op: 'closePath', args: [] }]
  }
  if (shape === 'circle' || shape === 'free') return [{ op: 'ellipse', args: [x + w / 2, y + h / 2, w / 2, h / 2, 0, 0, Math.PI * 2] }]
  if (shape === 'round') return [{ op: 'roundRect', args: [x, y, w, h, radius] }]
  return [{ op: 'rect', args: [x, y, w, h] }]
}

/** Appels de dessin attendus pour un plan : fond noir, fond, vidéo, puis chaque calque (forme, découpe, image, bord). */
function expectedCalls(f: Frame): { op: string; args: number[]; state?: Record<string, unknown> }[] {
  const out: { op: string; args: number[]; state?: Record<string, unknown> }[] = [{ op: 'fillRect', args: [0, 0, W, H], state: { fillStyle: '#000' } }]
  const bg = f.background
  if (bg?.kind === 'color') out.push({ op: 'fillRect', args: [0, 0, W, H], state: { fillStyle: bg.color } })
  else if (bg) out.push({ op: 'drawImage', args: [...bg.src, ...bg.dst], state: { filter: filterOf(bg.blur, bg.brightness), globalAlpha: 1 } })
  if (f.video) out.push({ op: 'drawImage', args: [...f.video.src, ...f.video.dst], state: { filter: 'none', globalAlpha: 1 } })
  for (const l of f.layers) {
    out.push({ op: 'beginPath', args: [] }, ...shapeOps(l.shape, l.path, l.dst, l.radius), { op: 'clip', args: [] })
    out.push({ op: 'drawImage', args: [...l.src, ...l.dst], state: { globalAlpha: l.alpha, filter: 'none' } })
    if (l.border) {
      const b = borderShape(l)
      out.push({ op: 'beginPath', args: [] }, ...shapeOps(l.shape, l.path, b.rect, b.radius))
      out.push({ op: 'stroke', args: [], state: { globalAlpha: l.alpha, lineWidth: l.borderWidth, strokeStyle: l.border } })
    }
  }
  return out
}

function checkDrawn(name: string, calls: Call[], f: Frame) {
  const want = expectedCalls(f)
  const got = calls.map(c => ({ op: c.op, args: c.args, state: c.state }))
  assert.deepEqual(got.map(c => c.op), want.map(c => c.op), `${name} : suite des appels`)
  const gaps = want.flatMap((w, i) => [
    ...diff(got[i].args, w.args, PX, `${name} ${w.op}#${i}`),
    ...Object.entries(w.state || {}).flatMap(([k, v]) => diff(got[i].state[k], v, 1e-6, `${name} ${w.op}#${i}.${k}`)),
  ])
  assert.deepEqual(gaps, [], `${name} : dessin différent de screenFrame`)
}

const base = (id: string, patch: Partial<Clip>): Clip => ({
  id, start: 10, end: 40, title: 'Moment', hook: '', reason: '', score: 80, caption: '', hashtags: [], status: 'draft', style: 'karaoke',
  ...patch,
})
const layer = (patch: Partial<Layer>): Layer => ({
  id: 'l1', name: 'Calque', src: { x: 0.3, y: 0.2, w: 0.3, h: 0.4 }, dst: { x: 0.1, y: 0.2, w: 0.8, h: 0.45 }, shape: 'rect',
  border: false, border_color: '#ffffff', track: null, start: null, end: null, enter: 'cut', exit: 'cut', ...patch,
})
const compose = (id: string, layers: Layer[], background: Composition['background'] = { type: 'blur', color: '#000000' }): Clip =>
  base(id, { layout: 'compose', composition: { template: 'custom', background, layers } })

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
