// La page de l'aperçu (page.ts) réécrit à la main le calcul de l'image d'après un plan de cadrage rendu de
// core/apps/clip/editor/clip-frame-plan.ts : elle est exécutée ici sur un faux canvas, son plan comme ses appels de dessin sont comparés à
// `planFrame` et `clipFrame` ; un plan null ou illisible redonne l'image de `screenFrame`.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import type { FramePlan } from '../../../../core/apps/clip/jobs/clip.ts'
import { screenFrame, type Frame } from '../../../../core/apps/clip/editor/clip-compose.ts'
import { FRAME_PLAN_CASES, type FramePlanCase } from '../../../../core/apps/clip/editor/clip-frame-plan.cases.ts'
import { clipFrame, frameSettings, planFrame } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import { H, PX, W, base, diff, drawnGaps, json, pageOpener, type Call } from './page-harness.ts'

const openPage = pageOpener(vm.runInNewContext)
const checkDrawn = (name: string, calls: Call[], f: Frame) => assert.deepEqual(drawnGaps(name, calls, f), [], name)

function cropCase(name: string, source: { w: number; h: number }, shots: [number, number][], at: number[]): FramePlanCase {
  const clip = base('pc', { layout: 'auto', status: 'done' })
  const plan: FramePlan = { source, kind: 'crop', shots, settings: frameSettings(clip) }
  return { name, clip: { ...clip, frame_plan: plan }, plan, at, vw: source.w, vh: source.h }
}
// 1280×720 : demi-largeur du cadre sur un demi-pixel de partie entière paire (202,5 → 202) et x non entier à tronquer,
// plans collés aux deux bords ; 1336×752 : partie entière impaire (211,5 → 212) ; source plus étroite que 9:16 : cadre
// de toute la largeur, centré en hauteur sur un demi-pixel.
const ROUNDING_1280 = cropCase('Source 1280×720, arrondis du rendu', { w: 1280, h: 720 }, [[0, 0.5004], [3, 0.02], [6, 0.99]],
  [10, 12.99, 13, 15.99, 16, 30])
const ROUNDING_1336 = cropCase('Source 1336×752, demi au pair supérieur', { w: 1336, h: 752 }, [[0, 0.4], [5, 0.97]], [10, 15, 30])
const PLAN_CASES: FramePlanCase[] = [
  ...FRAME_PLAN_CASES,
  ROUNDING_1280,
  ROUNDING_1336,
  cropCase('Source plus étroite que 9:16', { w: 1000, h: 1801 }, [[0, 0.5]], [10, 20]),
]

test('plan de cadrage rendu : plan de la page = planFrame = clipFrame, avant, pile et après chaque changement de plan', () => {
  const page = openPage()
  for (const c of PLAN_CASES) {
    for (const abs of c.at) {
      const name = `${c.name} à ${abs} s`
      const want = json(planFrame(c.clip, c.plan, abs, c.vw, c.vh, W, H))
      assert.deepEqual(diff(json(clipFrame(c.clip, abs, c.vw, c.vh, W, H)), want, 1e-9, name), [], `${name} : plan du cas non valable`)
      assert.deepEqual(diff(page.frameOf(c.clip, abs, c.vw, c.vh, c.plan), want, 1e-9, name), [], name)
    }
  }
})

test('plan de cadrage rendu : dessin de la page = planFrame', () => {
  for (const c of PLAN_CASES) {
    for (const abs of c.at) {
      const page = openPage({ vw: c.vw, vh: c.vh })
      page.send({ type: 'state', clip: c.clip, mode: 'clip', plan: c.plan, muted: false })
      page.video.currentTime = abs
      page.calls.length = 0
      page.step()
      checkDrawn(`${c.name} à ${abs} s`, page.calls, planFrame(c.clip, c.plan, abs, c.vw, c.vh, W, H))
    }
  }
})

test('plan de cadrage rendu : le cadre saute aux changements de plan, la taille fixe change les calques', () => {
  const [visage] = FRAME_PLAN_CASES
  const page = openPage()
  const x = (abs: number) => page.frameOf(visage.clip, abs, 1920, 1080, visage.plan).video?.src[0]
  assert.equal(x(14.49), x(10))
  assert.notEqual(x(14.5), x(14.49))
  assert.equal(x(14.51), x(14.5))
  assert.notEqual(x(22), x(21.99))
  const follow = FRAME_PLAN_CASES.find(c => c.name === 'Calques avec suivi de taille')
  const fixed = FRAME_PLAN_CASES.find(c => c.name === 'Calques rendus à taille fixe')
  assert.ok(follow && fixed)
  const src = (c: FramePlanCase) => page.frameOf(c.clip, 15, 1920, 1080, c.plan).layers.map(l => l.src)
  assert.notDeepEqual(src(fixed), src(follow))
})

test('plan de cadrage rendu : demi-largeur du cadre arrondie au pair (202,5 → 202, 211,5 → 212)', () => {
  for (const [c, width] of [[ROUNDING_1280, 404], [ROUNDING_1336, 424]] as const) {
    const page = openPage({ vw: c.vw, vh: c.vh })
    assert.equal(page.frameOf(c.clip, 10, c.vw, c.vh, c.plan).video?.src[2], width, c.name)
    assert.equal(planFrame(c.clip, c.plan, 10, c.vw, c.vh, W, H).video?.src[2], width, c.name)
  }
})

test('plan de cadrage rendu sur une vidéo plus petite que la source du plan : image de planFrame à la taille de la vidéo', () => {
  for (const c of FRAME_PLAN_CASES) {
    assert.deepEqual(c.plan.source, { w: 1920, h: 1080 })
    for (const abs of c.at) {
      const name = `${c.name} à ${abs} s, vidéo 640×360`
      const want = planFrame(c.clip, c.plan, abs, 640, 360, W, H)
      const page = openPage({ vw: 640, vh: 360 })
      assert.deepEqual(diff(page.frameOf(c.clip, abs, 640, 360, c.plan), json(want), 1e-9, name), [], name)
      page.send({ type: 'state', clip: c.clip, mode: 'clip', plan: c.plan, muted: false })
      page.video.currentTime = abs
      page.calls.length = 0
      page.step()
      checkDrawn(name, page.calls, want)
    }
  }
  const [visage] = FRAME_PLAN_CASES
  assert.equal(planFrame(visage.clip, visage.plan, 10, 640, 360, W, H).video?.src[3], 360)
})

test('plan null ou illisible : image et dessin d’après les réglages du clip, comme sans plan', () => {
  const page0 = openPage()
  for (const c of FRAME_PLAN_CASES) {
    for (const abs of c.at) {
      const name = `${c.name} à ${abs} s`
      const want = screenFrame(c.clip, abs, c.vw, c.vh, W, H)
      assert.deepEqual(diff(page0.frameOf(c.clip, abs, c.vw, c.vh), json(want), PX, name), [], name)
      for (const plan of [null, undefined, { kind: 'crop', shots: [[0, 0.9]] }, 'crop']) {
        const page = openPage({ vw: c.vw, vh: c.vh })
        page.send({ type: 'state', clip: c.clip, mode: 'clip', plan, muted: false })
        page.video.currentTime = abs
        page.calls.length = 0
        page.step()
        checkDrawn(`${name}, plan ${JSON.stringify(plan)}`, page.calls, want)
      }
    }
  }
  const [visage] = FRAME_PLAN_CASES
  assert.notDeepEqual(page0.frameOf(visage.clip, 22, 1920, 1080), page0.frameOf(visage.clip, 22, 1920, 1080, visage.plan))
})

test('son coupé selon le message state', () => {
  const page = openPage()
  assert.equal(page.video.muted, false)
  page.send({ type: 'state', clip: base('m', {}), mode: 'source', plan: null, muted: true })
  assert.equal(page.video.muted, true)
  page.send({ type: 'state', clip: base('m', {}), mode: 'source', plan: null, muted: false })
  assert.equal(page.video.muted, false)
  page.send({ type: 'state', clip: base('m', {}), mode: 'clip', plan: null, muted: true })
  page.send({ type: 'state', clip: base('m', {}), mode: 'clip' })
  assert.equal(page.video.muted, false)
})
