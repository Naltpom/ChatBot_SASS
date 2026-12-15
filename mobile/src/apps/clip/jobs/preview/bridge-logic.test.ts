import { test } from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import type { Clip, Word } from '../../../../core/apps/clip/jobs/clip.ts'
import { FRAME_PLAN_CASES } from '../../../../core/apps/clip/editor/clip-frame-plan.cases.ts'
import { planCropBox } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import {
  containRect, cookieScript, fallbackVideoRect, injectScript, overlayContent, parsePageMessage, previewAspect, previewEngine,
  playbackGate, previewFrame, resolvePlan, stateMessage, throttle, type PageCommand, type Timer,
} from './bridge-logic.ts'

const clip = (patch: Partial<Clip> = {}): Clip => ({
  id: 'c1', start: 10, end: 40, title: 'Moment', hook: 'Regardez bien', reason: '', score: 80, caption: '', hashtags: [],
  status: 'draft', style: 'karaoke', layout: 'auto', ...patch,
})

/** Rejoue le code injecté comme le ferait la WebView et rend le message reçu par la page. */
const received = (code: string): unknown => {
  const got: unknown[] = []
  const sandbox: Record<string, unknown> = { __cm: (m: unknown) => got.push(m) }
  sandbox.window = sandbox
  assert.equal(vm.runInNewContext(code, sandbox), true)
  assert.equal(got.length, 1)
  return JSON.parse(JSON.stringify(got[0]))
}

test('injectScript : guillemets, retours ligne, </script>, U+2028 et U+2029 arrivent intacts', () => {
  const title = 'Il a dit "non"\net \'oui\' </script><script>alert(1)</script> \u2028 fin \u2029 \\ `x` ${y}'
  const msg = stateMessage(clip({ title }), 'clip', null, false, 12)
  const code = injectScript(msg)
  assert.ok(!code.includes('</script>'))
  assert.ok(!code.includes('\u2028') && !code.includes('\u2029'))
  assert.ok(!/[\n\r]/.test(code))
  assert.deepEqual(received(code), JSON.parse(JSON.stringify(msg)))
})

test('injectScript : chaque commande', () => {
  const cmds: PageCommand[] = [{ type: 'play' }, { type: 'pause' }, { type: 'seek', t: 12.5 }, { type: 'load', src: '/api/x/proxy.mp4' }]
  for (const c of cmds) assert.deepEqual(received(injectScript(c)), c)
  assert.deepEqual(stateMessage(clip(), 'source', null, false),
    { type: 'state', clip: { ...clip(), frame_plan: null }, mode: 'source', plan: null, muted: false })
})

test('stateMessage : plan de cadrage et son coupé arrivent à la page, le plan une seule fois', () => {
  const { clip: c, plan } = FRAME_PLAN_CASES[0]
  assert.ok(c.frame_plan)
  const bare = { ...c, frame_plan: null }
  const msg = stateMessage(c, 'clip', plan, true, 14.5)
  assert.deepEqual(msg, { type: 'state', clip: bare, mode: 'clip', plan, muted: true, t: 14.5 })
  assert.deepEqual(received(injectScript(msg)), JSON.parse(JSON.stringify(msg)))
  assert.deepEqual(received(injectScript(stateMessage(c, 'source', null, false))),
    JSON.parse(JSON.stringify({ type: 'state', clip: bare, mode: 'source', plan: null, muted: false })))
  assert.equal(c.frame_plan, plan)
})

test('resolvePlan : absent → plan du clip s’il vaut encore, null → aucun, valeur → telle quelle', () => {
  const { clip: c, plan } = FRAME_PLAN_CASES[0]
  assert.equal(resolvePlan(c, undefined), c.frame_plan)
  assert.equal(resolvePlan({ ...c, layout: 'center' }, undefined), null)
  assert.equal(resolvePlan(clip(), undefined), null)
  assert.equal(resolvePlan(c, null), null)
  const other = FRAME_PLAN_CASES[1].plan
  assert.equal(resolvePlan(c, other), other)
  assert.equal(resolvePlan(clip(), plan), plan)
})

test('cookieScript : le cookie est posé tel quel', () => {
  const cookie = 'chapote_session=a"b</script>\u2028; Path=/api/cm/admin/proto-cut/jobs/20261204-141530-a1b2c3/; Secure; SameSite=Strict; Max-Age=600'
  const doc = { cookie: '' }
  const sandbox = { document: doc }
  assert.equal(vm.runInNewContext(cookieScript(cookie), sandbox), true)
  assert.equal(doc.cookie, cookie)
  assert.ok(!cookieScript(cookie).includes('</script>'))
})

test('parsePageMessage : message lu, message illisible ignoré', () => {
  assert.deepEqual(parsePageMessage(JSON.stringify({ t: 12.3, duration: 60, playing: true, ready: true, error: null, fps: 58 })),
    { t: 12.3, duration: 60, playing: true, ready: true, error: null, fps: 58 })
  assert.deepEqual(parsePageMessage(JSON.stringify({ t: 1, duration: 0, playing: false, ready: false, error: 'media:4',
    image: { x: 0, y: 0.2, w: 1, h: 0.6 } })),
  { t: 1, duration: 0, playing: false, ready: false, error: 'media:4', image: { x: 0, y: 0.2, w: 1, h: 0.6 } })
  assert.equal(parsePageMessage('pas du json'), null)
  assert.equal(parsePageMessage(''), null)
  assert.equal(parsePageMessage(null), null)
  assert.equal(parsePageMessage(42), null)
  assert.equal(parsePageMessage('null'), null)
  assert.equal(parsePageMessage('[]'), null)
  assert.equal(parsePageMessage(JSON.stringify({ t: 'x', duration: 1, playing: true, ready: true })), null)
  assert.equal(parsePageMessage(JSON.stringify({ t: 1, duration: 1, playing: 'oui', ready: true })), null)
  assert.equal(parsePageMessage(JSON.stringify({ t: 1, duration: 1, playing: true, ready: true, error: 3 })), null)
  const loose = parsePageMessage(JSON.stringify({ t: 1, duration: 1, playing: true, ready: true, fps: 'x', image: { x: 1 } }))
  assert.deepEqual(loose, { t: 1, duration: 1, playing: true, ready: true, error: null })
})

test('previewEngine : WebView seulement si le module natif est là, jamais sur le web', () => {
  assert.equal(previewEngine(true, 'ios'), 'webview')
  assert.equal(previewEngine(true, 'android'), 'webview')
  assert.equal(previewEngine(false, 'android'), 'fallback')
  assert.equal(previewEngine(false, 'ios'), 'fallback')
  assert.equal(previewEngine(true, 'web'), 'fallback')
  assert.equal(previewEngine(false, 'web'), 'fallback')
})

const fakeTimer = () => {
  let now = 0
  let jobs: { at: number; fn: () => void; id: number }[] = []
  let id = 0
  const timer: Timer = {
    now: () => now,
    set: (fn, ms) => { jobs.push({ at: now + ms, fn, id: ++id }); return id },
    clear: h => { jobs = jobs.filter(j => j.id !== h) },
  }
  const advance = (ms: number) => {
    const end = now + ms
    for (;;) {
      const next = jobs.filter(j => j.at <= end).sort((a, b) => a.at - b.at)[0]
      if (!next) break
      jobs = jobs.filter(j => j !== next)
      now = next.at
      next.fn()
    }
    now = end
  }
  return { timer, advance }
}

test('throttle : premier message tout de suite, puis 10 par seconde au plus, le dernier n’est jamais perdu', () => {
  const { timer, advance } = fakeTimer()
  const sent: [number, number][] = []
  const th = throttle<number>(v => sent.push([timer.now(), v]), 100, timer)
  for (let i = 0; i < 60; i++) { th.push(i); advance(16) }
  advance(500)
  assert.deepEqual(sent[0], [0, 0])
  assert.equal(sent.at(-1)[1], 59)
  for (let i = 1; i < sent.length; i++) assert.ok(sent[i][0] - sent[i - 1][0] >= 100, `écart ${sent[i][0] - sent[i - 1][0]} ms`)
  const firstSecond = sent.filter(([at]) => at < 1000).length
  assert.ok(firstSecond <= 10, `${firstSecond} messages dans la première seconde`)
})

test('throttle : flush envoie tout de suite, cancel oublie la valeur en attente', () => {
  const { timer, advance } = fakeTimer()
  const sent: number[] = []
  const th = throttle<number>(v => sent.push(v), 100, timer)
  th.push(1)
  th.push(2)
  th.flush()
  assert.deepEqual(sent, [1, 2])
  th.push(3)
  th.cancel()
  advance(1000)
  assert.deepEqual(sent, [1, 2])
  th.flush()
  assert.deepEqual(sent, [1, 2])
})

test('containRect et previewAspect', () => {
  assert.deepEqual(containRect(16 / 9, 320, 180), { x: 0, y: 0, w: 320, h: 180 })
  assert.deepEqual(containRect(16 / 9, 180, 320), { x: 0, y: 109.375, w: 180, h: 101.25 })
  assert.deepEqual(containRect(9 / 16, 320, 320), { x: 70, y: 0, w: 180, h: 320 })
  assert.deepEqual(containRect(0, 320, 180), { x: 0, y: 0, w: 320, h: 180 })
  assert.equal(previewAspect('clip', 16 / 9), 9 / 16)
  assert.equal(previewAspect('source', 16 / 9), 16 / 9)
  assert.equal(previewAspect('source', 0.3), 9 / 16)
  assert.equal(previewAspect('source', 0), 16 / 9)
})

test('fallbackVideoRect : cadre 9:16 décalé d’après centerX, source entière sinon', () => {
  const W = 180, H = 320
  const centered = fallbackVideoRect(clip({ layout: 'auto' }), 16 / 9, 'clip', W, H)
  assert.equal(centered.h, H)
  assert.ok(Math.abs(centered.w - H * 16 / 9) < 1e-9)
  assert.ok(Math.abs(centered.x + (centered.w - W) / 2) < 1e-9)
  const left = fallbackVideoRect(clip({ layout: 'fixed', crop_x: 0 }), 16 / 9, 'clip', W, H)
  assert.ok(Math.abs(left.x) < 1e-9)
  const right = fallbackVideoRect(clip({ layout: 'fixed', crop_x: 1 }), 16 / 9, 'clip', W, H)
  assert.ok(Math.abs(right.x + right.w - W) < 1e-9)
  const fixed = fallbackVideoRect(clip({ layout: 'fixed', crop_x: 0.3 }), 16 / 9, 'clip', W, H)
  assert.ok(Math.abs(-fixed.x + W / 2 - 0.3 * fixed.w) < 1e-9)
  assert.deepEqual(fallbackVideoRect(clip({ layout: 'blur' }), 16 / 9, 'clip', W, H), containRect(16 / 9, W, H))
  assert.deepEqual(fallbackVideoRect(clip(), 9 / 16, 'clip', W, H), containRect(9 / 16, W, H))
  assert.deepEqual(fallbackVideoRect(clip(), 16 / 9, 'source', 320, 180), { x: 0, y: 0, w: 320, h: 180 })
})

test('fallbackVideoRect : avec un plan à 3 plans, le cadre du plan à l’instant lu', () => {
  const W = 180, H = 320, r = 16 / 9
  const { clip: c, plan } = FRAME_PLAN_CASES[0]
  const shown = (abs: number) => {
    const rect = fallbackVideoRect(c, r, 'clip', W, H, plan, abs)
    return { x: -rect.x / rect.w, y: -rect.y / rect.h, w: W / rect.w, h: H / rect.h, ratio: rect.w / rect.h }
  }
  for (const abs of [12, 20]) {
    const box = planCropBox(plan, abs)
    assert.ok(box)
    const got = shown(abs)
    for (const k of ['x', 'y', 'w', 'h'] as const) assert.ok(Math.abs(got[k] - box[k]) < 1e-3, `${abs} s : ${k} ${got[k]} ≠ ${box[k]}`)
    assert.ok(Math.abs(got.ratio - r) < 1e-9)
  }
  assert.notEqual(shown(12).x, shown(20).x)
  assert.equal(shown(12).x, shown(12.5).x)
})

test('fallbackVideoRect : plan « vidéo entière », calques ou absent', () => {
  const W = 180, H = 320, r = 16 / 9
  const whole = FRAME_PLAN_CASES.find(c => c.plan.kind === 'whole')
  const compose = FRAME_PLAN_CASES.find(c => c.plan.kind === 'compose')
  assert.ok(whole && compose)
  assert.deepEqual(fallbackVideoRect(clip({ layout: 'auto' }), r, 'clip', W, H, whole.plan, 15), containRect(r, W, H))
  assert.deepEqual(fallbackVideoRect(compose.clip, r, 'clip', W, H, compose.plan, 15), fallbackVideoRect(compose.clip, r, 'clip', W, H))
  const [visage] = FRAME_PLAN_CASES
  assert.deepEqual(fallbackVideoRect(visage.clip, r, 'source', W, H, visage.plan, 20), containRect(r, W, H))
  assert.deepEqual(fallbackVideoRect(visage.clip, r, 'clip', W, H, null, 20), fallbackVideoRect(clip({ layout: 'auto' }), r, 'clip', W, H))
})

test('previewFrame : image pleine en mode clip, image de la page ou calculée en mode source', () => {
  assert.deepEqual(previewFrame('clip', 180, 320, 16 / 9, null), { width: 180, height: 320, image: { x: 0, y: 0, w: 180, h: 320 } })
  assert.deepEqual(previewFrame('source', 320, 180, 16 / 9, { x: 0.1, y: 0, w: 0.8, h: 1 }),
    { width: 320, height: 180, image: { x: 32, y: 0, w: 256, h: 180 } })
  assert.deepEqual(previewFrame('source', 320, 180, 16 / 9, null), { width: 320, height: 180, image: { x: 0, y: 0, w: 320, h: 180 } })
})

const words: Word[] = [['un', 10, 10.4], ['deux', 10.5, 10.9], ['trois', 11, 11.4], ['quatre', 11.5, 11.9], ['cinq', 12, 12.4],
  ['six', 12.5, 12.9], ['sept', 13, 13.4]]
const placement = { sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13 }

test('overlayContent : accroche les premières secondes seulement', () => {
  assert.equal(overlayContent(clip(), words, 10, placement).hook, 'Regardez bien')
  assert.equal(overlayContent(clip(), words, 13.1, placement).hook, 'Regardez bien')
  assert.equal(overlayContent(clip(), words, 13.3, placement).hook, null)
  assert.equal(overlayContent(clip(), words, 5, placement).hook, null)
  assert.equal(overlayContent(clip({ hook: '' }), words, 10, placement).hook, null)
})

test('overlayContent : sous-titres par groupe selon le style, majuscules sauf sobre', () => {
  assert.deepEqual(overlayContent(clip({ style: 'karaoke' }), words, 11.6, placement).caption, { words: ['QUATRE', 'CINQ', 'SIX'], active: 0 })
  assert.deepEqual(overlayContent(clip({ style: 'pop' }), words, 11.6, placement).caption, { words: ['TROIS', 'QUATRE'], active: 1 })
  assert.deepEqual(overlayContent(clip({ style: 'sobre' }), words, 11.6, placement).caption,
    { words: ['un', 'deux', 'trois', 'quatre', 'cinq', 'six'], active: 3 })
  assert.equal(overlayContent(clip(), words, 45, placement).caption, null)
  assert.equal(overlayContent(clip(), words, 30, placement).caption, null)
})

test('overlayContent : emplacement du clip, sinon des réglages ; voile d’un clip validé', () => {
  const o = overlayContent(clip(), words, 11, placement)
  assert.deepEqual([o.subBottom, o.hookTop, o.side, o.locked], [0.71, 0.13, 0.14, null])
  const own = overlayContent(clip({ sub_bottom: 0.5, hook_top: 0.2, status: 'running' }), words, 11, placement)
  assert.deepEqual([own.subBottom, own.hookTop, own.locked], [0.5, 0.2, 'running'])
  assert.equal(overlayContent(clip({ status: 'todo' }), words, 11, placement).locked, 'todo')
  assert.equal(overlayContent(clip({ status: 'done' }), words, 11, placement).locked, null)
})

test('playbackGate : la lecture lancée par le changement de source et arrivée après la pause n\'est pas rapportée', () => {
  const g = playbackGate()
  g.want(false)
  assert.deepEqual(g.change(true), { playing: false, stop: true })
  assert.equal(g.playing, false)
  g.want(true)
  assert.deepEqual(g.change(true), { playing: true, stop: false })
  assert.equal(g.playing, true)
  g.want(false)
  assert.equal(g.playing, false)
  assert.deepEqual(g.change(false), { playing: false, stop: false })
})

test('playbackGate : déplacement hors lecture, la lecture n\'est plus demandée ; en lecture, elle continue', () => {
  const g = playbackGate()
  g.want(true)
  g.change(true)
  g.seek()
  assert.equal(g.playing, true)
  assert.deepEqual(g.change(true), { playing: true, stop: false })
  g.change(false)
  g.seek()
  assert.deepEqual(g.change(true), { playing: false, stop: true })
})

test('playbackGate : chargement avec reprise, la lecture reste demandée', () => {
  const g = playbackGate()
  g.want(true)
  assert.deepEqual(g.change(true), { playing: true, stop: false })
})
