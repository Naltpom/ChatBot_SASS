// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-frame-plan.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip, FramePlan, Layer } from '../jobs/clip.ts'
import { OUT_H, OUT_W, compositionFrame, cropBox, screenFrame, takenPx } from './clip-compose.ts'
import { FRAME_PLAN_CASES } from './clip-frame-plan.cases.ts'
import {
  FRAME_PANEL_TEXT, FRAME_SETTINGS, SEEK_PAUSED, SEEK_PLAYING, clipFrame, clipToSource, framePanel, frameSettings, isPlanValid,
  keptRanges, needsSeek, planCropBox, planFrame, renderedComposition, shotAt, sourceCropBox, takenBox, takenZones, toSource, validPlan,
  type Span,
} from './clip-frame-plan.ts'

const W = 360, H = 640
const defined = <T>(v: T | null | undefined): T => { assert.ok(v != null); return v }
const byName = (name: string) => defined(FRAME_PLAN_CASES.find(c => c.name === name))
const clip = (p: Partial<Clip> = {}): Clip => ({
  id: 'c1', start: 10, end: 40, title: 'Moment', hook: '', reason: '', score: null, caption: '', hashtags: [], status: 'done', ...p,
})
const withPlan = (c: Clip, plan: Omit<FramePlan, 'settings' | 'source'>): Clip =>
  ({ ...c, frame_plan: { source: { w: 1920, h: 1080 }, ...plan, settings: frameSettings(c) } })

// Coupes du cas « Qui parle dérushé » : passages gardés sans calage (clip) et calés à 25 images/s (plan du rendu).
const derushed = byName('Qui parle dérushé')

test('toSource : valeurs de cuts.to_source sur les passages du clip (pile sur une coupe, fin, avant 0, au-delà)', () => {
  const kept = keptRanges(derushed.clip)
  assert.deepEqual(kept, [[10, 12.5], [13, 20.01], [21.23, 29.5]])
  const want: Span[] = [[-1, 10], [0, 10], [2.4999, 12.4999], [2.5, 13], [5, 15.5], [9.51, 21.23], [9.52, 21.24], [17.78, 29.5], [99, 29.5]]
  for (const [t, src] of want) assert.equal(toSource(t, kept), src, `t = ${t}`)
})

test('toSource : valeurs de cuts.to_source sur les passages calés du rendu', () => {
  const kept = defined(derushed.plan.kept)
  const want: Span[] = [[-1, 10], [0, 10], [2.52, 13], [5, 15.48], [9.56, 21.200000000000003], [9.57, 21.21], [17.88, 29.52], [99, 29.52]]
  for (const [t, src] of want) assert.equal(toSource(t, kept), src, `t = ${t}`)
  assert.equal(toSource(3, []), 0)
})

test('clipToSource : sans coupe start + t, borné au clip ; avec plan, ses passages gardés', () => {
  const plain = clip()
  assert.equal(clipToSource(plain, 0), 10)
  assert.equal(clipToSource(plain, 12.34), 22.34)
  assert.equal(clipToSource(plain, 30), 40)
  assert.equal(clipToSource(plain, 31), 40)
  assert.equal(clipToSource(byName('Visage en 3 plans').clip, 4.5), 14.5)
  assert.equal(clipToSource(derushed.clip, 9.56), 21.200000000000003)
  assert.equal(clipToSource(derushed.clip, 17.88), 29.52)
})

test('clipToSource : clip rendu sans plan converti d’après ses coupes', () => {
  const old = { ...derushed.clip, frame_plan: undefined }
  assert.equal(clipToSource(old, 2.5), 13)
  assert.equal(clipToSource(old, 9.52), 21.24)
  assert.equal(clipToSource({ ...old, derush: { rhythm: 'none' } }, 9.52), 19.52)
})

test('clipToSource : plan sans réglages = chemin sans plan', () => {
  const broken = { ...derushed.clip, frame_plan: { ...defined(derushed.clip.frame_plan), settings: undefined } } as unknown as Clip
  assert.equal(clipToSource(broken, 9.52), clipToSource({ ...derushed.clip, frame_plan: undefined }, 9.52))
  assert.equal(clipToSource(broken, 9.52), 21.24)
})

test('shotAt : escalier, un plan vaut dès son instant, le premier vaut avant', () => {
  const shots: Span[] = [[0, 0.3], [4.5, 0.62], [12, 0.45]]
  assert.equal(shotAt(shots, -1), 0.3)
  assert.equal(shotAt(shots, 4.49), 0.3)
  assert.equal(shotAt(shots, 4.5), 0.62)
  assert.equal(shotAt(shots, 11.99), 0.62)
  assert.equal(shotAt(shots, 12), 0.45)
  assert.equal(shotAt(shots, 99), 0.45)
  assert.equal(shotAt([], 3), null)
})

// Cadre en pixels de la source, [crop_x, w, h, x, y] → [cw, ch, x, y] d'après le filtre crop= de
// reframe.crop_filter([(0.0, crop_x)], w, h, 1080, 1920).
const CROP_FILTER: [number, number, number, number[]][] = [
  [0, 1920, 1080, [608, 1080, 0, 0]], [0.3, 1920, 1080, [608, 1080, 272, 0]], [0.5, 1920, 1080, [608, 1080, 656, 0]],
  [0.62, 1920, 1080, [608, 1080, 886, 0]], [1, 1920, 1080, [608, 1080, 1312, 0]],
  [0, 1280, 720, [404, 720, 0, 0]], [0.3, 1280, 720, [404, 720, 182, 0]], [0.5, 1280, 720, [404, 720, 438, 0]],
  [0.62, 1280, 720, [404, 720, 591, 0]], [1, 1280, 720, [404, 720, 876, 0]],
  [0, 1440, 1080, [608, 1080, 0, 0]], [0.3, 1440, 1080, [608, 1080, 128, 0]], [0.5, 1440, 1080, [608, 1080, 416, 0]],
  [0.62, 1440, 1080, [608, 1080, 588, 0]], [1, 1440, 1080, [608, 1080, 832, 0]],
  [0, 3840, 2160, [1216, 2160, 0, 0]], [0.3, 3840, 2160, [1216, 2160, 544, 0]], [0.5, 3840, 2160, [1216, 2160, 1312, 0]],
  [0.62, 3840, 2160, [1216, 2160, 1772, 0]], [1, 3840, 2160, [1216, 2160, 2624, 0]],
  [0.5, 1080, 1080, [608, 1080, 236, 0]], [0.5, 720, 1600, [720, 1280, 0, 160]],
]

test('planCropBox : au pixel près du filtre crop= de reframe.crop_filter (bords, milieu, largeur paire arrondie au pair)', () => {
  const { plan } = byName('Visage en 3 plans')
  for (const [x, w, h, [cw, ch, px, py]] of CROP_FILTER) {
    const b = defined(planCropBox({ ...plan, source: { w, h }, shots: [[0, x]] }, 10))
    assert.deepEqual([b.w * w, b.h * h, b.x * w, b.y * h].map(v => Math.round(v * 1e6) / 1e6), [cw, ch, px, py], `${w}×${h} x = ${x}`)
  }
})

test('planCropBox : cadre du plan en cours, instants absolus de la source ; null hors recadrage ou sans source', () => {
  const { plan } = byName('Visage en 3 plans')
  const px = (abs: number) => Math.round(defined(planCropBox(plan, abs)).x * 1920)
  assert.equal(px(14.49), 272)
  assert.equal(px(14.5), 886)
  assert.equal(px(22), 560)
  assert.equal(planCropBox(byName('Flou : vidéo entière').plan, 10), null)
  assert.equal(planCropBox({ ...plan, source: { w: 0, h: 0 } }, 10), null)
})

test('planFrame : plan d’un seul plan Fixe = même cadre que screenFrame, à un pixel de la source près', () => {
  const { clip: c, plan } = byName('Fixe d’un seul plan')
  for (const abs of [10, 25]) {
    const got = defined(planFrame(c, plan, abs, 1920, 1080, W, H).video), want = defined(screenFrame(c, abs, 1920, 1080, W, H).video)
    assert.deepEqual(got.dst, want.dst)
    got.src.forEach((v, i) => assert.ok(Math.abs(v - want.src[i]) < 1, `src[${i}] ${v} / ${want.src[i]}`))
  }
})

test('planFrame : recadrage au plan du moment, vidéo entière, calques', () => {
  const visage = byName('Visage en 3 plans')
  const at = (abs: number) => planFrame(visage.clip, visage.plan, abs, 640, 360, W, H).video?.src[0]
  assert.equal(at(14.49), defined(planCropBox(visage.plan, 14.49)).x * 640)
  assert.equal(at(14.5), defined(planCropBox(visage.plan, 14.5)).x * 640)
  assert.notEqual(at(14.49), at(14.5))
  const flou = byName('Flou : vidéo entière')
  assert.deepEqual(planFrame(flou.clip, flou.plan, 12, 1920, 1080, W, H), screenFrame(flou.clip, 12, 1920, 1080, W, H))
  const calques = byName('Calques avec suivi de taille')
  const comp = defined(calques.clip.composition)
  assert.deepEqual(planFrame(calques.clip, calques.plan, 15, 1920, 1080, W, H), compositionFrame(comp, 15, 10, 30, 1920, 1080, W, H))
})

test('planFrame : repli taille fixe, zone prise sans suivi de taille', () => {
  const fixed = byName('Calques rendus à taille fixe')
  const comp = defined(renderedComposition(fixed.plan))
  assert.ok(comp.layers.every(l => l.follow_size === false))
  assert.equal(defined(fixed.clip.composition).layers[1].follow_size, true)
  const frame = planFrame(fixed.clip, fixed.plan, 15, 1920, 1080, W, H)
  assert.deepEqual(frame, compositionFrame(comp, 15, 10, 30, 1920, 1080, W, H))
  const followed = planFrame(fixed.clip, { ...fixed.plan, fixed_size: undefined }, 15, 1920, 1080, W, H)
  assert.notDeepEqual(frame.layers[1].src, followed.layers[1].src)
})

test('takenBox : zone prise en parts de la source, zoom et taille suivie compris, taille fixe si repli', () => {
  const l: Layer = defined(byName('Calques avec suivi de taille').clip.composition).layers[1]
  const [x, y, w, h] = takenPx(l, 15, 1920, 1080)
  assert.deepEqual(takenBox(l, 15, 1920, 1080), { x: x / 1920, y: y / 1080, w: w / 1920, h: h / 1080 })
  const fixed = takenBox(l, 15, 1920, 1080, true)
  const [, , fw] = takenPx({ ...l, follow_size: false }, 15, 1920, 1080)
  assert.equal(fixed.w, fw / 1920)
  assert.notEqual(fixed.w, w / 1920)
  assert.ok(takenBox({ ...l, zoom: 2 }, 15, 1920, 1080).w < takenBox(l, 15, 1920, 1080).w)
})

test('isPlanValid : faux dès qu’un des huit réglages change, vrai si seul un autre champ change', () => {
  const base = clip({ layout: 'auto', crop_x: 0.5, target: { t: 12, x: 0.4, y: 0.5 }, derush: { rhythm: 'normal' },
    cuts: [{ start: 12, end: 12.5, kind: 'silence', reason: '', active: true }],
    composition: { template: 'custom', background: { type: 'blur', color: '#000000' }, layers: [] } })
  const c = withPlan(base, { kind: 'crop', shots: [[0, 0.5]] })
  assert.equal(FRAME_SETTINGS.length, 8)
  assert.ok(isPlanValid(c, c.frame_plan))
  assert.ok(isPlanValid({ ...c, hook: 'Autre accroche', title: 'Autre', style: 'pop', sub_bottom: 0.6 }, c.frame_plan))
  const changed: Partial<Clip>[] = [
    { start: 10.5 }, { end: 39 }, { layout: 'fixed' }, { crop_x: 0.4 }, { target: { t: 12, x: 0.45, y: 0.5 } },
    { composition: { template: 'custom', background: { type: 'color', color: '#000000' }, layers: [] } },
    { derush: { rhythm: 'light' } }, { cuts: [{ start: 12, end: 12.5, kind: 'silence', reason: '', active: false }] },
  ]
  for (const p of changed) assert.equal(isPlanValid({ ...c, ...p }, c.frame_plan), false, Object.keys(p)[0])
  assert.equal(isPlanValid(c, null), false)
  assert.equal(validPlan({ ...c, crop_x: 0.4 }), null)
  assert.equal(validPlan(c), c.frame_plan)
})

test('isPlanValid : absent = null, bornes au centième comme le serveur', () => {
  const c = withPlan(clip({ layout: 'auto' }), { kind: 'crop', shots: [[0, 0.5]] })
  const plan = defined(c.frame_plan)
  assert.equal(plan.settings.crop_x, null)
  assert.ok(isPlanValid({ ...c, crop_x: undefined, cuts: undefined }, plan))
  assert.ok(isPlanValid({ ...c, start: 10.001, end: 39.996 }, { ...plan, settings: { ...plan.settings, end: 40 } }))
  assert.ok(isPlanValid({ ...c, start: 10.125 }, { ...plan, settings: { ...plan.settings, start: 10.12 } }))
  assert.equal(isPlanValid({ ...c, start: 10.01 }, plan), false)
  const comp = { template: 'custom', background: { type: 'blur' as const, color: '#000000' }, layers: [] }
  const withComp = withPlan(clip({ layout: 'compose', composition: { ...comp, reason: undefined } }), { kind: 'compose' })
  assert.ok(isPlanValid({ ...withComp, composition: comp }, withComp.frame_plan))
})

test('isPlanValid : recadrage sans taille de source ou sans plans → ne vaut pas, cadre des réglages', () => {
  const r = 16 / 9
  const visage = byName('Visage en 3 plans').clip
  const plan = defined(visage.frame_plan)
  const noSource = { ...visage, frame_plan: { ...plan, source: { w: 0, h: 0 } } }
  assert.equal(validPlan(noSource), null)
  assert.equal(validPlan({ ...visage, frame_plan: { ...plan, shots: [] } }), null)
  assert.deepEqual(sourceCropBox(noSource, 14.5, r), { box: cropBox(noSource, r), real: false })
  assert.equal(framePanel(noSource, r).kind, 'indicative')
  const fixe = byName('Fixe d’un seul plan').clip
  const fixeNoSource = { ...fixe, frame_plan: { ...defined(fixe.frame_plan), source: { w: 0, h: 0 } } }
  assert.deepEqual(sourceCropBox(fixeNoSource, 12, r), { box: cropBox(fixeNoSource, r), real: true })
  const whole = byName('Flou : vidéo entière').clip
  assert.ok(validPlan({ ...whole, frame_plan: { ...defined(whole.frame_plan), source: { w: 0, h: 0 } } }))
})

test('takenZones : zone vraiment prise par les calques suivis à l’instant, zoom compris, comme au rendu', () => {
  const k = byName('Calques avec suivi de taille')
  const zones = takenZones(k.clip, 14, 16 / 9)
  assert.deepEqual(zones.map(z => z.id), ['l1', 'l2'])
  const head = defined(k.clip.composition).layers[1]
  assert.deepEqual(zones[1], { id: head.id, name: head.name, shape: head.shape, box: takenBox(head, 14, 1920, 1080) })
  assert.notDeepEqual(takenZones(k.clip, 18, 16 / 9)[1].box, zones[1].box)
})

test('takenZones : calques rendus à taille fixe, la zone garde sa taille, le suivi déplace son centre', () => {
  const k = byName('Calques rendus à taille fixe')
  const head = defined(k.clip.composition).layers[1]
  const box = takenZones(k.clip, 14, 16 / 9)[1].box
  assert.deepEqual(box, takenBox(head, 14, 1920, 1080, true))
  assert.notDeepEqual(box, takenBox(head, 14, 1920, 1080))
})

test('takenZones : proportions du plan avant `ratio` ; plan qui ne vaut plus → composition du clip et `ratio`', () => {
  const k = byName('Calques avec suivi de taille')
  assert.deepEqual(takenZones(k.clip, 14, 1), takenZones(k.clip, 14, 16 / 9))
  const comp = defined(k.clip.composition)
  const moved = { ...comp, layers: comp.layers.map(l => (l.id === 'l1' ? { ...l, zoom: 2 } : l)) }
  const edited: Clip = { ...k.clip, composition: moved }
  assert.equal(validPlan(edited), null)
  assert.deepEqual(takenZones(edited, 14, 16 / 9)[0].box, takenBox(moved.layers[0], 14, 1920, 1080))
  assert.deepEqual(takenZones(edited, 14, 1)[0].box, takenBox(moved.layers[0], 14, 1080, 1080))
})

test('takenZones : calque hors de sa fenêtre, aucune zone ; sans calques, liste vide', () => {
  const k = byName('Calques avec suivi de taille')
  const comp = defined(k.clip.composition)
  const windowed: Clip = { ...k.clip, frame_plan: null, composition: { ...comp, layers: [{ ...comp.layers[0], start: 5, end: 10 }] } }
  assert.equal(takenZones(windowed, 12, 16 / 9).length, 0)
  assert.equal(takenZones(windowed, 16, 16 / 9).length, 1)
  assert.deepEqual(takenZones(clip({ layout: 'fixed', crop_x: 0.5 }), 12, 16 / 9), [])
  assert.deepEqual(takenZones(clip({ layout: 'compose', composition: { ...comp, layers: [] } }), 12, 16 / 9), [])
})

test('framePanel : genre et texte selon le cadrage, avec ou sans plan, source verticale', () => {
  const r = 16 / 9
  const kind = (c: Clip, ratio = r) => framePanel(c, ratio).kind
  for (const layout of ['fixed', 'left', 'center', 'right'] as const) assert.equal(kind(clip({ layout })), 'real')
  for (const layout of ['auto', 'speaker'] as const) assert.equal(kind(clip({ layout })), 'indicative')
  assert.equal(kind(clip({ layout: 'track', target: { t: 12, x: 0.4, y: 0.5 } })), 'indicative')
  assert.equal(kind(clip({ layout: 'track' })), 'real')
  assert.equal(kind(clip()), 'indicative')
  assert.equal(kind(clip({ layout: 'blur' })), 'whole')
  assert.equal(kind(clip({ layout: 'auto' }), 9 / 16), 'whole')
  assert.equal(kind(clip({ layout: 'fixed' }), 0.7), 'whole')
  assert.equal(kind(byName('Calques avec suivi de taille').clip), 'compose')
  assert.equal(kind(clip({ layout: 'compose' })), 'real')
  const visage = byName('Visage en 3 plans').clip
  assert.equal(kind(visage), 'real')
  assert.equal(kind({ ...visage, start: 11 }), 'indicative')
  const old = { ...visage, frame_plan: undefined }
  assert.equal(kind(old), 'indicative')
  assert.equal(kind(byName('Qui parle dérushé').clip), 'real')
  assert.equal(kind(byName('Flou : vidéo entière').clip), 'whole')
  assert.deepEqual(framePanel(visage, r), { kind: 'real', text: FRAME_PANEL_TEXT.real })
  assert.deepEqual(framePanel(old, r), { kind: 'indicative', text: FRAME_PANEL_TEXT.indicative })
  assert.deepEqual(framePanel(clip({ layout: 'blur' }), r), { kind: 'whole', text: FRAME_PANEL_TEXT.whole })
  assert.equal(framePanel(byName('Calques avec suivi de taille').clip, r).text, null)
  assert.equal(FRAME_PANEL_TEXT.real, 'Vidéo d’origine : le cadre montre ce qui sera gardé.')
})

test('sourceCropBox et clipFrame : plan valable suivi, sinon cadre des réglages', () => {
  const r = 1920 / 1080
  const visage = byName('Visage en 3 plans').clip
  assert.deepEqual(sourceCropBox(visage, 14.5, r), { box: planCropBox(defined(visage.frame_plan), 14.5), real: true })
  const retouched = { ...visage, end: 35 }
  assert.deepEqual(sourceCropBox(retouched, 14.5, r), { box: cropBox(retouched, r), real: false })
  assert.deepEqual(sourceCropBox(clip({ layout: 'fixed', crop_x: 0.2 }), 12, r), { box: cropBox({ layout: 'fixed', crop_x: 0.2 }, r), real: true })
  assert.equal(sourceCropBox(clip({ layout: 'blur' }), 12, r), null)
  assert.equal(sourceCropBox(byName('Calques avec suivi de taille').clip, 12, r), null)
  assert.deepEqual(clipFrame(visage, 22, 1920, 1080, OUT_W, OUT_H), planFrame(visage, defined(visage.frame_plan), 22, 1920, 1080, OUT_W, OUT_H))
  assert.deepEqual(clipFrame(retouched, 22, 1920, 1080, OUT_W, OUT_H), screenFrame(retouched, 22, 1920, 1080, OUT_W, OUT_H))
})

test('needsSeek : tolérance en lecture entre 0,25 et 0,5 s, à l’image près à l’arrêt', () => {
  assert.ok(SEEK_PLAYING >= 0.25 && SEEK_PLAYING <= 0.5)
  assert.ok(SEEK_PAUSED <= 0.05)
  assert.equal(needsSeek(10, 10.2, true), false)
  assert.equal(needsSeek(10, 10.6, true), true)
  assert.equal(needsSeek(10.6, 10, true), true)
  assert.equal(needsSeek(10, 10.03, false), false)
  assert.equal(needsSeek(10, 10.1, false), true)
})

test('cas de référence : chaque plan vaut pour son clip, image identique à clipFrame', () => {
  for (const c of FRAME_PLAN_CASES) {
    assert.ok(isPlanValid(c.clip, c.plan), c.name)
    for (const abs of c.at) assert.deepEqual(clipFrame(c.clip, abs, c.vw, c.vh, W, H), planFrame(c.clip, c.plan, abs, c.vw, c.vh, W, H))
  }
})
