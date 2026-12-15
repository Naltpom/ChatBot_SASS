import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip } from '../../../../core/apps/clip/jobs/clip.ts'
import { FRAME_PLAN_CASES } from '../../../../core/apps/clip/editor/clip-frame-plan.cases.ts'
import { SEEK_PAUSED, SEEK_PLAYING, clipToSource } from '../../../../core/apps/clip/editor/clip-frame-plan.ts'
import {
  BIG_JUMP_S, END_MARGIN_S, MAX_DRIFT_S, MAX_LEAD_S, PLAY_RETRY_MS, RESIDUAL_S, SEEK_GAP_MS, SEEK_GRACE_MS, SOURCE_START, createFollower,
  followKey, followStep, sourceNow, sourceReport, sourceToClip, type FollowTarget, type SourceState,
} from './follow-logic.ts'

const byName = (name: string) => {
  const c = FRAME_PLAN_CASES.find(x => x.name === name)
  assert.ok(c, name)
  return c
}
const plain: Clip = {
  id: 'c1', start: 10, end: 40, title: 'Moment', hook: '', reason: '', score: 80, caption: '', hashtags: [], status: 'done',
  style: 'karaoke', layout: 'fixed', crop_x: 0.5,
}
const at = (patch: Partial<SourceState>): SourceState => ({ ...SOURCE_START, ...patch })

test('à l’arrêt : source placée à début du moment + temps du MP4, à l’image près', () => {
  const s = followStep(plain, 4, false, at({ t: 10 }), 1000)
  assert.equal(s.target, 14)
  assert.equal(s.seek, 14)
  assert.equal(s.command, null)
  assert.deepEqual([s.next.t, s.next.at, s.next.seekAt], [14, 1000, 1000])
  assert.equal(followStep(plain, 4, false, at({ t: 14 + SEEK_PAUSED / 2 }), 1000).seek, null)
  assert.equal(followStep(plain, 4, false, at({ t: 14 + SEEK_PAUSED * 2 }), 1000).seek, 14)
})

test('en lecture : pas de déplacement sous le seuil de lecture, déplacement au-delà', () => {
  const playing = at({ t: 14, at: 1000, playing: true, asked: true })
  assert.equal(followStep(plain, 4 + SEEK_PLAYING / 2, true, playing, 1000).seek, null)
  const far = followStep(plain, 4 + SEEK_PLAYING * 2, true, playing, 1000)
  assert.ok(far.seek != null && Math.abs(far.seek - (14 + SEEK_PLAYING * 2)) < 1e-9)
})

test('en lecture, la source avance entre deux rapports : pas de déplacement pour ce seul retard', () => {
  const s = at({ t: 14, at: 1000, playing: true, asked: true })
  assert.equal(sourceNow(s, 1300), 14.3)
  assert.equal(followStep(plain, 4.6, true, s, 1300).seek, null)
  assert.equal(sourceNow(s, 9000), 14 + MAX_DRIFT_S)
  assert.equal(sourceNow({ ...s, playing: false }, 9000), 14)
})

test('lecture demandée une fois tant que la source peut encore la rapporter, pause redemandée tant qu’elle se dit en lecture', () => {
  const first = followStep(plain, 0, true, at({ t: 10 }), 0)
  assert.equal(first.command, 'play')
  assert.deepEqual([first.next.asked, first.next.askAt], [true, 0])
  assert.equal(followStep(plain, 0.1, true, first.next, 100).command, null)
  const stop = followStep(plain, 2, false, at({ t: 12, playing: true, asked: true }), 0)
  assert.equal(stop.command, 'pause')
  assert.deepEqual([stop.next.asked, stop.next.playing], [false, false])
  assert.equal(followStep(plain, 2, false, stop.next, 50).command, null)
  assert.equal(followStep(plain, 2, false, { ...stop.next, playing: true }, 50).command, 'pause')
  assert.equal(followStep(plain, 2, false, at({ t: 12 }), 0).command, null)
})

test('rapports partis avant un déplacement ignorés pendant le délai, sauf leur état de lecture', () => {
  const s = followStep(plain, 10, true, at({ t: 10, playing: true, asked: true, at: 0 }), 1000).next
  assert.equal(s.t, 20)
  const stale = sourceReport(s, 10.2, true, 1000 + SEEK_GRACE_MS - 1)
  assert.deepEqual([stale.t, stale.at, stale.playing], [20, 1000, true])
  assert.equal(followStep(plain, 10.1, true, stale, 1000 + SEEK_GRACE_MS - 1).seek, null)
  const fresh = sourceReport(s, 20.3, false, 1000 + SEEK_GRACE_MS)
  assert.deepEqual([fresh.t, fresh.at, fresh.playing], [20.3, 1000 + SEEK_GRACE_MS, false])
})

test('clip dérushé : la source saute la coupe en même temps que le MP4', () => {
  const c = byName('Qui parle dérushé').clip
  const before = followStep(c, 2.4, false, at({ t: 10 }), 0)
  assert.equal(before.target, 12.4)
  const after = followStep(c, 2.6, false, at({ t: 12.4 }), 0)
  assert.equal(after.target, clipToSource(c, 2.6))
  assert.ok(Math.abs(after.target - 13.08) < 1e-9)
  assert.equal(after.seek, after.target)
})

test('clip rendu sans plan : temps converti d’après ses coupes, sans erreur', () => {
  const c: Clip = { ...byName('Qui parle dérushé').clip, frame_plan: null }
  assert.ok(Math.abs(followStep(c, 2.6, false, at({ t: 0 }), 0).target - 13.1) < 1e-9)
})

test('lecture perdue (refusée, coupée par un rechargement) : redemandée, puis attendue de nouveau', () => {
  const asked = followStep(plain, 1, true, at({ t: 11 }), 0).next
  assert.equal(followStep(plain, 1.5, true, asked, PLAY_RETRY_MS).command, null)
  const again = followStep(plain, 1.6, true, asked, PLAY_RETRY_MS + 1)
  assert.equal(again.command, 'play')
  assert.equal(again.next.askAt, PLAY_RETRY_MS + 1)
  assert.equal(followStep(plain, 1.7, true, again.next, PLAY_RETRY_MS + 100).command, null)
  const playing = sourceReport(asked, 11.5, true, 500)
  assert.equal(followStep(plain, 1.6, true, playing, PLAY_RETRY_MS + 1).command, null)
})

test('fin du clip, MP4 à sa fin en lecture : aucune lecture demandée, qui ramènerait la source au début du moment', () => {
  assert.equal(followStep(plain, 30, true, at({ t: 10 }), 0).command, null)
  assert.equal(followStep(plain, 30 - END_MARGIN_S / 2, true, at({ t: 39.9 }), 0).command, null)
  const lost = at({ t: 39.95, asked: true, askAt: 0 })
  assert.equal(followStep(plain, 30, true, lost, PLAY_RETRY_MS * 3).command, null)
  assert.equal(followStep(plain, 30 - END_MARGIN_S * 2, true, at({ t: 39.8 }), 0).command, 'play')
  const c = byName('Qui parle dérushé').clip
  const last = clipToSource(c, Infinity)
  assert.ok(last <= c.end)
  assert.equal(followStep(c, 1000, true, at({ t: last }), 0).command, null)
})

test('déplacements rapprochés en lecture : pas de rafale, un déplacement au plus par écart', () => {
  let s = at({ t: 14, at: 0, playing: true, asked: true })
  const seeks: number[] = []
  // La source rapporte toujours un retard au-delà du seuil (elle repart de la dernière image clé).
  for (let now = 0; now <= 3000; now += 100) {
    const clipT = 4 + now / 1000
    s = sourceReport(s, 14 + now / 1000 - SEEK_PLAYING * 2, true, now)
    const step = followStep(plain, clipT, true, s, now)
    if (step.seek != null) seeks.push(now)
    s = step.next
  }
  assert.ok(seeks.length >= 2 && seeks.length <= 4, String(seeks))
  for (let i = 1; i < seeks.length; i++) assert.ok(seeks[i] - seeks[i - 1] >= SEEK_GAP_MS, String(seeks))
})

test('à l’arrêt, déplacements rapprochés suivis tout de suite (curseur du lecteur)', () => {
  const first = followStep(plain, 2, false, at({ t: 10 }), 0)
  assert.equal(first.seek, 12)
  assert.equal(followStep(plain, 5, false, first.next, 50).seek, 15)
})

const near = (a: number | null, b: number) => a != null && Math.abs(a - b) < 1e-6

test('temps de la source → temps du MP4 : passages gardés mis bout à bout, une coupe compte pour la fin du passage d’avant', () => {
  const c = byName('Qui parle dérushé').clip
  for (const t of [0, 1, 2.5, 2.6, 5, 9.6]) assert.ok(Math.abs(sourceToClip(c, clipToSource(c, t)) - t) < 1e-9, String(t))
  assert.ok(Math.abs(sourceToClip(c, 12.8) - 2.52) < 1e-9)
  assert.equal(sourceToClip(c, 9), -1)
  assert.equal(sourceToClip(plain, 25), 15)
})

// Clip « Qui parle dérushé » : passages [10, 12.52], [13, 20.04]… ; la coupe tombe à 2,52 s du MP4.
test('coupe sautée par l’aperçu un peu avant le MP4 : la source n’est pas ramenée avant la coupe', () => {
  const c = byName('Qui parle dérushé').clip
  const jumped = at({ t: 13, at: 1000, playing: true, asked: true })
  assert.equal(followStep(c, 2.48, true, jumped, 1000).seek, null)
  assert.equal(followStep(c, 2.5, true, jumped, 1050).seek, null)
  assert.equal(followStep(c, 2.62, true, jumped, 1100).seek, null)
  const tooFar = followStep(c, 2.48, true, at({ t: 13.5, at: 1000, playing: true, asked: true }), 1000)
  assert.ok(near(tooFar.seek, clipToSource(c, 2.48)))
})

test('coupe sautée par le MP4 avant l’aperçu : la source saute avec lui, même juste après un recalage', () => {
  const c = byName('Qui parle dérushé').clip
  const behind = at({ t: 12.5, at: 900, playing: true, asked: true, seekAt: 500 })
  const step = followStep(c, 2.56, true, behind, 1000)
  assert.ok(near(step.seek, clipToSource(c, 2.56)), String(step.seek))
  assert.ok(Math.abs((step.seek ?? 0) - 13.04) < 1e-9)
})

test('retard laissé par un recalage en lecture, sous le seuil : repris une fois l’écart passé, en visant plus loin', () => {
  const seeked = followStep(plain, 4, true, at({ t: 13, at: 0, playing: true, asked: true }), 0)
  assert.equal(seeked.seek, 14)
  assert.equal(seeked.next.check, true)
  // La source a atterri 0,24 s derrière le MP4 et le reste.
  let s = sourceReport(seeked.next, 14.81, true, SEEK_GAP_MS + 50)
  assert.equal(followStep(plain, 4 + (SEEK_GAP_MS - 100) / 1000, true, s, SEEK_GAP_MS - 100).seek, null)
  const fix = followStep(plain, 5.1, true, s, SEEK_GAP_MS + 100)
  assert.ok(Math.abs(fix.next.lead - 0.24) < 1e-9, String(fix.next.lead))
  assert.ok(near(fix.seek, 15.1 + 0.24), String(fix.seek))
  // Recalé juste : plus rien à reprendre, l'avance apprise reste.
  s = sourceReport(fix.next, 16.15, true, 2 * SEEK_GAP_MS + 150)
  const steady = followStep(plain, 6.2, true, s, 2 * SEEK_GAP_MS + 200)
  assert.equal(steady.seek, null)
  assert.deepEqual([steady.next.check, +steady.next.lead.toFixed(6)], [false, 0.24])
  assert.equal(followStep(plain, 7.3, true, sourceReport(steady.next, 17.3 - RESIDUAL_S * 0.9, true, 3300), 3300).seek, null)
  const capped = followStep(plain, 4, true, at({ t: 13, at: 1500, playing: true, asked: true, seekAt: 0, check: true, lead: 0.4 }), 1500)
  assert.equal(capped.next.lead, MAX_LEAD_S)
})

test('grand saut du curseur du MP4 juste après un recalage : suivi tout de suite', () => {
  const s = at({ t: 14, at: 900, playing: true, asked: true, seekAt: 800 })
  assert.equal(followStep(plain, 4.6, true, s, 1000).seek, null)
  const jump = followStep(plain, 4.1 + BIG_JUMP_S, true, s, 1000)
  assert.ok(near(jump.seek, 14.1 + BIG_JUMP_S))
})

function fakeSource(onSeek?: () => void) {
  const calls: string[] = []
  const handle: FollowTarget = {
    seek(t) { calls.push(`seek ${t}`); onSeek?.() },
    play() { calls.push('play') },
    pause() { calls.push('pause') },
  }
  return { calls, ref: { current: handle } }
}

test('suivi : rapports d’un autre clip.mp4 ignorés, instant montré publié aux abonnés', () => {
  let now = 0
  const f = createFollower(() => now)
  const { calls, ref } = fakeSource()
  const other: Clip = { ...plain, id: 'c2', start: 100, end: 130 }
  f.setClip(plain, true, ref)
  let heard = 0
  const off = f.subscribe(() => heard++)
  f.clipTime(followKey(plain), 2, false)
  assert.deepEqual(calls, ['seek 12'])
  assert.deepEqual(f.seen(), { key: followKey(plain), t: 12 })
  assert.equal(heard, 1)
  f.setClip(other, true, ref)
  now = 1000
  f.clipTime(followKey(plain), 3, true)
  assert.deepEqual(calls, ['seek 12'])
  f.clipTime(followKey(other), 0, false)
  assert.deepEqual(calls, ['seek 12', 'seek 100'])
  assert.deepEqual(f.seen(), { key: followKey(other), t: 100 })
  off()
  f.clipTime(followKey(other), 1, false)
  assert.equal(heard, 2)
})

test('suivi : un rapport de la source pendant l’ordre de déplacement part de l’état à jour', () => {
  const f = createFollower(() => 0)
  let inner = 0
  const src = fakeSource(() => { if (inner++ === 0) f.sourceTime(10, false) })
  f.setClip(plain, true, src.ref)
  f.clipTime(followKey(plain), 4, true)
  assert.deepEqual(src.calls, ['seek 14', 'play'])
})

test('suivi : aperçu de la source absent ou caché, rien n’est demandé', () => {
  const f = createFollower(() => 0)
  const src = fakeSource()
  f.setClip(plain, false, src.ref)
  f.clipTime(followKey(plain), 4, true)
  f.setClip(plain, true, { current: null })
  f.clipTime(followKey(plain), 4, true)
  assert.deepEqual(src.calls, [])
  assert.equal(f.seen(), null)
})
