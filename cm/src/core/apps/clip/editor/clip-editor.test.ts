// FICHIER COPIÉ depuis shared/cm-core/apps/clip/editor/clip-editor.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { scoreTone, type Clip, type Word } from '../jobs/clip.ts'
import {
  CLIP_STATE, DEFAULT_PLACEMENT, EDIT_LAYOUTS, LOCKED, adviceOf, applyPatch, bestPlatform, captionGroupSize, clampBounds, dragBounds,
  durationHint, editLayout, mergeServerClips, montageChecks, montageScore, newMoment, nextClipId, nextDraft, parseHashtags, payload,
  pxToTime, sameSubStyleForAll, scoreToneStrict, visibleWords,
} from './clip-editor.ts'

const clip = (id: string, p: Partial<Clip> = {}): Clip => ({
  id, start: 0, end: 30, title: 'Titre', hook: '', reason: '', score: null, caption: '', hashtags: [], status: 'draft', ...p,
})

test('mergeServerClips : clip tenu par le serveur repris entier, sinon champs du serveur seulement', () => {
  const local = [clip('c1', { start: 10, title: 'local' }), clip('c2', { start: 50, title: 'local', hook: 'h' })]
  const server = [
    clip('c1', { start: 10, title: 'serveur', status: 'running' }),
    clip('c2', { start: 99, title: 'serveur', status: 'done', score: 88, rendered_at: 7 }),
  ]
  const [a, b] = mergeServerClips(local, server, new Set())
  assert.equal(a.title, 'serveur'); assert.equal(a.status, 'running')
  assert.equal(b.title, 'local'); assert.equal(b.start, 50); assert.equal(b.hook, 'h')
  assert.equal(b.status, 'done'); assert.equal(b.score, 88); assert.equal(b.rendered_at, 7)
  const todo = mergeServerClips([clip('c1', { title: 'local' })], [clip('c1', { title: 'serveur', status: 'todo' })], new Set())
  assert.equal(todo[0].title, 'serveur')
})

test('mergeServerClips : nouveaux clips ajoutés sauf supprimés ici, tri par début', () => {
  const local = [clip('c2', { start: 40 })]
  const server = [clip('c2', { start: 40 }), clip('c1', { start: 5 }), clip('c3', { start: 20 })]
  const out = mergeServerClips(local, server, new Set(['c3']))
  assert.deepEqual(out.map(c => c.id), ['c1', 'c2'])
  assert.deepEqual(mergeServerClips([clip('c9')], [], new Set()).map(c => c.id), ['c9'])
})

test('mergeServerClips : état de publication repris de chaque réponse', () => {
  const scheduled = { state: 'scheduled' as const, published: 0, scheduled: 1, failed: 0, removed: 0, draft: 0, manual: 0,
    next_at: '2026-12-05T09:00:00Z', published_at: null, platforms: ['tiktok'] }
  const none = { ...scheduled, state: 'none' as const, scheduled: 0, removed: 1, next_at: null, platforms: [] }
  const [a] = mergeServerClips([clip('c1', { title: 'local' })], [clip('c1', { status: 'done', publication: scheduled })], new Set())
  assert.deepEqual(a.publication, scheduled); assert.equal(a.title, 'local')
  const [b] = mergeServerClips([a], [clip('c1', { status: 'done', publication: none })], new Set())
  assert.deepEqual(b.publication, none)
})

test('mergeServerClips : plan de cadrage du serveur repris sur un brouillon, jamais envoyé', () => {
  const plan = { source: { w: 1920, h: 1080 }, kind: 'crop' as const, shots: [[0, 0.4]] as [number, number][],
    settings: { start: 0, end: 30, layout: 'auto' as const, crop_x: null, target: null, composition: null, derush: null, cuts: null } }
  const [a] = mergeServerClips([clip('c1', { title: 'local', hook: 'retouche' })], [clip('c1', { status: 'draft', frame_plan: plan })], new Set())
  assert.deepEqual(a.frame_plan, plan); assert.equal(a.hook, 'retouche')
  const [b] = mergeServerClips([a], [clip('c1', { status: 'draft' })], new Set())
  assert.equal(b.frame_plan, undefined)
  assert.equal('frame_plan' in payload(a), false)
})

test('payload : champs envoyés, nuls explicites', () => {
  const p = payload(clip('c1', { status: 'done', kpis: {}, composition: undefined, crop_x: 0.4 }))
  assert.deepEqual(Object.keys(p).sort(), ['caption', 'composition', 'crop_x', 'end', 'hashtags', 'hook', 'hook_top', 'id', 'layout',
    'reason', 'score', 'start', 'style', 'sub_bottom', 'target', 'title'])
  assert.equal(p.composition, null); assert.equal(p.score, null); assert.equal(p.crop_x, 0.4)
})

test('applyPatch : verrou ignoré, créé ou erreur → à valider', () => {
  const running = clip('c1', { status: 'running' })
  assert.equal(applyPatch(running, { title: 'x' }), running)
  assert.equal(applyPatch(clip('c1', { status: 'todo' }), { title: 'x' }).title, 'Titre')
  assert.equal(applyPatch(clip('c1', { status: 'done' }), { title: 'x' }).status, 'draft')
  assert.equal(applyPatch(clip('c1', { status: 'error' }), { hook: 'h' }).status, 'draft')
  const d = applyPatch(clip('c1'), { title: 'x', status: 'done' })
  assert.equal(d.title, 'x'); assert.equal(d.status, 'draft')
  assert.ok(LOCKED.has('todo') && LOCKED.has('running') && !LOCKED.has('done'))
  assert.deepEqual(CLIP_STATE.done, { label: 'Créé', tone: 'ok' })
  assert.deepEqual(DEFAULT_PLACEMENT, { sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13 })
})

test('clampBounds : 3 s à 180 s, dans la vidéo, au centième', () => {
  assert.deepEqual(clampBounds(10, 11, 100), [10, 13])
  assert.deepEqual(clampBounds(10, 300, 1000), [10, 190])
  assert.deepEqual(clampBounds(-5, 20, 100), [0, 20])
  assert.deepEqual(clampBounds(99, 120, 100), [97, 100])
  assert.deepEqual(clampBounds(1.2345, 9.8765, 100), [1.23, 9.88])
  assert.deepEqual(clampBounds(0, 20, 0), [0, 20])
})

test('nextDraft : circulaire, sans le clip lui-même', () => {
  const cs = [clip('a'), clip('b', { status: 'done' }), clip('c', { status: 'todo' }), clip('d')]
  assert.equal(nextDraft(0, cs), 3)
  assert.equal(nextDraft(3, cs), 0)
  assert.equal(nextDraft(0, [clip('a'), clip('b', { status: 'done' })]), -1)
  assert.equal(nextDraft(0, []), -1)
})

test('nextClipId et newMoment : 30 s calées sur un mot, style et cadrage du projet', () => {
  assert.equal(nextClipId([clip('c1'), clip('c7'), clip('x')]), 'c8')
  assert.equal(nextClipId([]), 'c1')
  const words: Word[] = [['bonjour', 41.2, 41.6], ['à', 41.7, 41.8]]
  const m = newMoment(41, 600, words, { style: 'pop' }, 'c9')
  assert.equal(m.id, 'c9'); assert.equal(m.start, 41.2); assert.equal(m.end, 71.2)
  assert.equal(m.status, 'draft'); assert.equal(m.style, 'pop'); assert.equal(m.layout, 'auto')
  const end = newMoment(590, 600, [], {}, 'c1')
  assert.equal(end.start, 570); assert.equal(end.end, 600); assert.equal(end.style, 'karaoke')
  const short = newMoment(5, 20, [], { layout: 'blur' }, 'c1')
  assert.equal(short.start, 0); assert.equal(short.end, 20); assert.equal(short.layout, 'blur')
})

test('captionGroupSize et parseHashtags', () => {
  assert.equal(captionGroupSize('pop'), 2)
  assert.equal(captionGroupSize('sobre'), 6)
  assert.equal(captionGroupSize('karaoke'), 3)
  assert.equal(captionGroupSize(undefined), 3)
  assert.deepEqual(parseHashtags('astuce, #cuisine  rapide'), ['#astuce', '#cuisine', '#rapide'])
  assert.deepEqual(parseHashtags(''), [])
  assert.equal(parseHashtags(Array.from({ length: 14 }, (_, i) => `t${i}`).join(' ')).length, 10)
})

test('sameSubStyleForAll : verrouillés intacts, créé modifié → à valider', () => {
  const ref = { sub_bottom: 0.6, style: 'pop' as const }
  const out = sameSubStyleForAll([
    clip('a', { status: 'running', sub_bottom: 0.8 }),
    clip('b', { status: 'done', sub_bottom: 0.8, style: 'pop' }),
    clip('c', { status: 'done', sub_bottom: 0.6, style: 'pop' }),
    clip('d', { status: 'error' }),
  ], ref)
  assert.equal(out[0].sub_bottom, 0.8)
  assert.equal(out[1].status, 'draft'); assert.equal(out[1].sub_bottom, 0.6)
  assert.equal(out[2].status, 'done')
  assert.equal(out[3].status, 'error'); assert.equal(out[3].style, 'pop')
})

test('durationHint : bornes 15, 60, 90', () => {
  const l = (s: number) => durationHint(s).label
  assert.equal(l(14), 'Très court')
  assert.equal(l(15), 'Durée idéale')
  assert.equal(l(60), 'Durée idéale')
  assert.equal(l(61), 'Un peu long')
  assert.equal(l(90), 'Un peu long')
  assert.equal(l(91), 'Long : à couper')
  assert.equal(durationHint(91).tone, 'danger')
})

test('scoreToneStrict (75 / 55) plus sévère que scoreTone (75 / 50)', () => {
  assert.equal(scoreToneStrict(null), 'muted')
  assert.equal(scoreToneStrict(75), 'ok')
  assert.equal(scoreToneStrict(55), 'warn')
  assert.equal(scoreToneStrict(52), 'danger')
  assert.equal(scoreTone(52), 'warn')
  assert.equal(scoreToneStrict(10), 'danger')
  assert.equal(scoreTone(10), 'muted')
})

test('bestPlatform, montageScore, montageChecks', () => {
  assert.equal(bestPlatform(undefined), null)
  assert.equal(bestPlatform({ platforms: [{ id: 'tiktok', fit: 40 }, { id: 'shorts', fit: 90 }, { id: 'reels', fit: 60 }] })?.id, 'shorts')
  assert.equal(montageScore(clip('a', { montage_kpi: { score: 70 }, composition: { score: 50, template: 't', background: { type: 'blur', color: '#000' }, layers: [] } })), 70)
  assert.equal(montageScore(clip('a', { composition: { score: 50, template: 't', background: { type: 'blur', color: '#000' }, layers: [] } })), 50)
  assert.equal(montageScore(clip('a')), null)
  const checks = montageChecks({ score: 60, details: { cadre: { ok: true, points: 10, max: 10, note: 'Cadre net' }, ia: { score: null, advice: [] } } })
  assert.deepEqual(checks.map(([k]) => k), ['cadre'])
  assert.deepEqual(montageChecks(undefined), [])
})

test('adviceOf : fusion dans l’ordre, sans doublon', () => {
  const c = clip('a', {
    advice: ['A', 'B'], montage_kpi: { score: 1, advice: ['B', 'C'] }, kpis: { advice: ['C', 'D'] },
    composition: { advice: ['A', 'E'], template: 't', background: { type: 'blur', color: '#000' }, layers: [] },
  })
  assert.deepEqual(adviceOf(c), ['A', 'B', 'C', 'D', 'E'])
  assert.deepEqual(adviceOf(clip('b')), [])
})

test('pxToTime', () => {
  assert.equal(pxToTime(50, 200, 40), 10)
  assert.equal(pxToTime(-100, 400, 60), -15)
  assert.equal(pxToTime(10, 0, 5), 50)
})

test('dragBounds : poignées bornées, déplacement qui garde la longueur', () => {
  assert.deepEqual(dragBounds('start', 10, 40, -5, 100), [5, 40])
  assert.deepEqual(dragBounds('start', 10, 40, 35, 100), [45, 48])
  assert.deepEqual(dragBounds('end', 10, 40, 500, 1000), [10, 190])
  assert.deepEqual(dragBounds('end', 10, 40, -50, 100), [10, 13])
  assert.deepEqual(dragBounds('move', 10, 40, 5, 100), [15, 45])
  assert.deepEqual(dragBounds('move', 10, 40, -20, 100), [0, 30])
  assert.deepEqual(dragBounds('move', 10, 40, 100, 100), [70, 100])
})

test('visibleWords : 44 px au moins entre deux mots, hors fenêtre exclus', () => {
  const words: Word[] = [['a', 0, 0.5], ['b', 10, 10.5], ['c', 10.5, 11], ['d', 12.2, 12.5], ['e', 50, 51]]
  assert.deepEqual(visibleWords(words, 5, 45, 400).map(w => w[0]), ['b'])
  assert.deepEqual(visibleWords(words, 5, 45, 4000).map(w => w[0]), ['b', 'c', 'd'])
  assert.deepEqual(visibleWords(words, 5, 45, 400, 10).map(w => w[0]), ['b', 'd'])
})

test('editLayout : Qui parle proposé et gardé, cadrage hors studio montré en Visage', () => {
  assert.ok(EDIT_LAYOUTS.some(([k, label]) => k === 'speaker' && label === 'Qui parle'))
  assert.equal(editLayout('speaker'), 'speaker')
  assert.equal(editLayout('compose'), 'compose')
  assert.equal(editLayout('left'), 'auto')
  assert.equal(editLayout(undefined), 'auto')
})
