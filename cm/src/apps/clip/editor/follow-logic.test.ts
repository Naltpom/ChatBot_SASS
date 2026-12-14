import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip } from '../../../core/apps/clip/jobs/clip.ts'
import { SEEK_PAUSED, SEEK_PLAYING, clipToSource } from '../../../core/apps/clip/editor/clip-frame-plan.ts'
import { FOLLOW_START, HAVE_FUTURE_DATA, SEEK_GRACE_MS, followStep, type FollowMemo, type MediaState } from './follow-logic.ts'

const plain: Clip = {
  id: 'c1', start: 10, end: 40, title: 'Moment', hook: '', reason: '', score: 80, caption: '', hashtags: [], status: 'done',
  style: 'karaoke', layout: 'fixed', crop_x: 0.5,
}
const media = (patch: Partial<MediaState>): MediaState =>
  ({ t: 0, paused: true, ended: false, seeking: false, readyState: 4, rate: 1, ...patch })
const playingMp4 = (t: number, patch: Partial<MediaState> = {}) => media({ t, paused: false, ...patch })
const memo = (patch: Partial<FollowMemo>): FollowMemo => ({ ...FOLLOW_START, ...patch })

test('à l’arrêt : source placée à début du moment + temps du MP4, à l’image près ; le recalage s’arrête de lui-même', () => {
  const s = followStep(plain, media({ t: 4 }), media({ t: 10 }), FOLLOW_START, 1000)
  assert.equal(s.target, 14)
  assert.equal(s.seek, 14)
  assert.equal(s.command, null)
  assert.deepEqual([s.next.seekAt, s.next.settling], [1000, true])
  assert.equal(followStep(plain, media({ t: 4 }), media({ t: 14 }), s.next, 1010).seek, null)
  assert.equal(followStep(plain, media({ t: 4 }), media({ t: 14 + SEEK_PAUSED / 2 }), FOLLOW_START, 0).seek, null)
  assert.equal(followStep(plain, media({ t: 4 }), media({ t: 14 + SEEK_PAUSED * 2 }), FOLLOW_START, 0).seek, 14)
})

test('à l’arrêt, déplacement venu d’ailleurs (clic dans la frise) : recalé tout de suite, même pendant un déplacement', () => {
  assert.equal(followStep(plain, media({ t: 4 }), media({ t: 25, seeking: true }), memo({ seekAt: 990, settling: true }), 1000).seek, 14)
})

test('en lecture : pas de déplacement sous le seuil de lecture, déplacement au-delà', () => {
  const src = media({ t: 14, paused: false })
  assert.equal(followStep(plain, playingMp4(4 + SEEK_PLAYING / 2), src, FOLLOW_START, 1000).seek, null)
  const far = followStep(plain, playingMp4(4 + SEEK_PLAYING * 2), src, FOLLOW_START, 1000)
  assert.ok(far.seek != null && Math.abs(far.seek - (14 + SEEK_PLAYING * 2)) < 1e-9)
})

test('en lecture, pas de rafale : aucun déplacement pendant celui en cours, avant le délai, ni avant que la source soit lisible', () => {
  const first = followStep(plain, playingMp4(10), media({ t: 10, paused: false }), FOLLOW_START, 1000)
  assert.equal(first.seek, 20)
  const late = media({ t: 19, paused: false })
  assert.equal(followStep(plain, playingMp4(10.2), { ...late, seeking: true }, first.next, 1000 + SEEK_GRACE_MS * 2).seek, null)
  assert.equal(followStep(plain, playingMp4(10.2), late, first.next, 1000 + SEEK_GRACE_MS - 1).seek, null)
  const loading = followStep(plain, playingMp4(10.5), { ...late, readyState: HAVE_FUTURE_DATA - 1 }, first.next, 1000 + SEEK_GRACE_MS * 2)
  assert.equal(loading.seek, null)
  assert.equal(loading.next.settling, true)
  const ready = followStep(plain, playingMp4(10.5), late, loading.next, 1000 + SEEK_GRACE_MS * 2)
  assert.equal(ready.seek, 20.5)
  assert.equal(followStep(plain, playingMp4(10.5), media({ t: 19, paused: false, seeking: true }), FOLLOW_START, 1000).seek, null)
})

test('MP4 en attente de données : compte comme à l’arrêt (source arrêtée, recalée à l’image)', () => {
  const s = followStep(plain, playingMp4(4, { readyState: HAVE_FUTURE_DATA - 1 }), media({ t: 14.2, paused: false }), FOLLOW_START, 0)
  assert.equal(s.command, 'pause')
  assert.equal(s.seek, 14)
  assert.equal(followStep(plain, playingMp4(4, { ended: true }), media({ t: 14, paused: false }), FOLLOW_START, 0).command, 'pause')
})

test('lecture demandée une seule fois tant qu’elle est en attente ; une pause l’annule', () => {
  const first = followStep(plain, playingMp4(0), media({ t: 10 }), FOLLOW_START, 0)
  assert.equal(first.command, 'play')
  assert.equal(first.next.starting, true)
  assert.equal(followStep(plain, playingMp4(0.1), media({ t: 10 }), first.next, 100).command, null)
  const stop = followStep(plain, media({ t: 0.1 }), media({ t: 10 }), first.next, 100)
  assert.equal(stop.command, 'pause')
  assert.equal(stop.next.starting, false)
  assert.equal(followStep(plain, media({ t: 0.1 }), media({ t: 10 }), stop.next, 150).command, null)
  assert.equal(followStep(plain, media({ t: 2 }), media({ t: 12, paused: false }), FOLLOW_START, 0).command, 'pause')
  assert.equal(followStep(plain, playingMp4(2), media({ t: 12, paused: false }), FOLLOW_START, 0).command, null)
})

test('vitesse du MP4 recopiée sur la source', () => {
  assert.equal(followStep(plain, playingMp4(2, { rate: 1.5 }), media({ t: 12, paused: false }), FOLLOW_START, 0).rate, 1.5)
  assert.equal(followStep(plain, playingMp4(2, { rate: 1.5 }), media({ t: 12, paused: false, rate: 1.5 }), FOLLOW_START, 0).rate, null)
})

test('coupes du dérush : instant visé converti comme au rendu', () => {
  const cut: Clip = { ...plain, derush: { rhythm: 'normal' }, cuts: [{ start: 12, end: 15, kind: 'silence', reason: '', active: true }] }
  const s = followStep(cut, media({ t: 3 }), media({ t: 0 }), FOLLOW_START, 0)
  assert.equal(s.target, clipToSource(cut, 3))
  assert.equal(s.target, 16)
  assert.equal(s.seek, 16)
})
