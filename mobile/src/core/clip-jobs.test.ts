// FICHIER COPIÉ depuis shared/cm-core/clip-jobs.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Clip, ClipPublication, Job, JobSummary, Segment, Settings, Step, StepName } from './clip.ts'
import {
  DEFAULT_FILTERS, DEFAULT_SERIES_PREFS, PUBLICATION_MARK, PUBLICATION_PILL, SERIES_PROBLEM, STATUS_PILL, canEdit, clipFileName,
  cookieLines, costRows, editLimit, isPartial, isStudio, jobPollActive, listPollActive, localInput, manualClip, notBefore, optionsOf,
  orderClips, parseCurrent, parseFilters, parseSeriesPrefs, postRef, publicationLine, publicationParts, publicationPill,
  publicationShown, rangePick, scheduleHint, searchPlan, segInClip, segmentSpan, seriesProblems, stepperClamp, toMin, tooLong, videoKey,
} from './clip-jobs.ts'

const JOB_ID = '20261204-141530-a1b2c3'

const settings = (p: Partial<Settings> = {}): Settings => ({
  model: 'claude-opus-5-5', model_suggest: 'claude-haiku-5-5', model_montage: 'claude-sonnet-5-5', montage_auto: true, effort: 'medium',
  whisper_model: 'base', language: 'auto', max_source_min: 90, clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto',
  instructions: '', review: true, sub_bottom: 0.71, sub_side: 0.14, hook_top: 0.13, has_key: true, key_hint: null, has_cookies: false,
  has_proxy: false, pc_url: '', pc_always: false, has_pc_token: false, models: [], whisper_models: [], ...p,
})

const clip = (p: Partial<Clip> = {}): Clip => ({
  id: 'c1', start: 10, end: 40, title: 'Un moment', hook: '', reason: '', score: 70, caption: '', hashtags: [], status: 'draft', ...p,
})

const step = (status: Step['status']): Step => ({ status, progress: status === 'done' ? 1 : 0 })
const job = (p: Partial<Job> = {}, transcribe: Step['status'] = 'done'): Job => ({
  id: JOB_ID, created_at: 0, updated_at: 0, status: 'done', step: 'render', message: null, error: null,
  steps: Object.fromEntries((['source', 'download', 'transcribe', 'analyze', 'render'] as StepName[])
    .map(k => [k, step(k === 'transcribe' ? transcribe : 'done')])) as Record<StepName, Step>,
  source: { kind: 'url', duration: 600 }, options: { clips: 0, min_sec: 20, max_sec: 60, style: 'karaoke', layout: 'auto' },
  clips: [], progress: 1, has_thumb: false, analysis: null, usage: null, ...p,
})

const summary = (status: JobSummary['status']): JobSummary => ({
  id: JOB_ID, created_at: 0, status, step: 'render', message: null, title: null, channel: null, duration: null, thumbnail: null,
  has_thumb: false, clips: 0, done: 0, progress: 0,
})

test('filtres : JSON cassé → défauts, fusion partielle, valeurs inconnues ignorées', () => {
  assert.deepEqual(parseFilters(null), DEFAULT_FILTERS)
  assert.deepEqual(parseFilters('{pas du json'), DEFAULT_FILTERS)
  assert.deepEqual(parseFilters('[1,2]'), DEFAULT_FILTERS)
  assert.deepEqual(parseFilters('{"cc":false,"region":"US"}'), { ...DEFAULT_FILTERS, cc: false, region: 'US' })
  assert.deepEqual(parseFilters('{"sort":"hasard","lang":"world","upload":"month"}'), { ...DEFAULT_FILTERS, lang: 'world', upload: 'month' })
})

test('liste en cours : thème connu ou recherche, sinon Tendances', () => {
  assert.deepEqual(parseCurrent(null), { theme: 'trend' })
  assert.deepEqual(parseCurrent('cassé'), { theme: 'trend' })
  assert.deepEqual(parseCurrent('{"theme":"humour"}'), { theme: 'humour' })
  assert.deepEqual(parseCurrent('{"theme":"inconnu"}'), { theme: 'trend' })
  assert.deepEqual(parseCurrent('{"q":"  podcast business "}'), { q: 'podcast business' })
  assert.deepEqual(parseCurrent('{"q":"   "}'), { theme: 'trend' })
  assert.deepEqual(parseCurrent('{"kind":"theme","id":"humour"}'), { theme: 'humour' }, 'forme gardée par le site')
  assert.deepEqual(parseCurrent('{"kind":"search","q":"recettes faciles"}'), { q: 'recettes faciles' }, 'forme gardée par le site')
  assert.deepEqual(parseCurrent('{"kind":"theme","q":"x"}'), { theme: 'trend' })
})

test('requête : recherche libre, thème (plus vues, cette semaine), tendances', () => {
  const f = { ...DEFAULT_FILTERS, sort: 'date' as const, cc: false, duration: 'long' as const }
  assert.deepEqual(searchPlan({ q: 'échecs' }, f),
    { kind: 'search', query: { q: 'échecs', sort: 'date', cc: false, duration: 'long', upload: 'any' } })
  assert.deepEqual(searchPlan({ theme: 'humour' }, f),
    { kind: 'search', query: { q: 'humour français stand up', sort: 'views', cc: false, duration: 'long', upload: 'week' } })
  assert.deepEqual(searchPlan({ theme: 'humour' }, { ...f, lang: 'world', upload: 'year' }),
    { kind: 'search', query: { q: 'stand up comedy', sort: 'views', cc: false, duration: 'long', upload: 'year' } })
  assert.deepEqual(searchPlan({ theme: 'trend' }, { ...f, region: 'GB' }), { kind: 'trending', region: 'GB', category: '0', longOnly: true })
  assert.deepEqual(searchPlan({ theme: 'trend' }, { ...f, duration: 'short' }), { kind: 'trending', region: 'FR', category: '0', longOnly: false })
})

test('videoKey : watch?v=, youtu.be, shorts, identifiant donné', () => {
  assert.equal(videoKey('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10'), 'dQw4w9WgXcQ')
  assert.equal(videoKey('https://youtu.be/dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
  assert.equal(videoKey('https://www.youtube.com/shorts/abc_DEF-12'), 'abc_DEF-12')
  assert.equal(videoKey('https://www.youtube.com/watch?v=x', 'dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
  assert.equal(videoKey('https://vimeo.com/123'), 'https://vimeo.com/123')
  assert.equal(videoKey(null), '')
})

test('options par défaut d’un projet et vidéo trop longue', () => {
  assert.equal(optionsOf(settings()).montage, 'ai')
  assert.equal(optionsOf(settings({ montage_auto: false })).montage, 'simple')
  assert.deepEqual(optionsOf(settings({ clips: 5, style: 'pop', instructions: 'drôle' })),
    { montage: 'ai', review: true, clips: 5, min_sec: 20, max_sec: 60, style: 'pop', layout: 'auto', instructions: 'drôle', model: 'claude-opus-5-5' })
  assert.equal(tooLong({ kind: 'url', duration: 90 * 60 + 1 }, settings()), true)
  assert.equal(tooLong({ kind: 'url', duration: 90 * 60 }, settings()), false)
  assert.equal(tooLong({ kind: 'url', duration: null }, settings()), false)
  assert.equal(tooLong({ kind: 'url', duration: 99999 }, null), false)
})

test('pastilles de statut : chaque statut a un libellé et un ton', () => {
  assert.deepEqual(Object.keys(STATUS_PILL).sort(), ['done', 'error', 'interrupted', 'queued', 'review', 'running'])
  assert.deepEqual(STATUS_PILL.review, { label: 'À valider', tone: 'info' })
  assert.deepEqual(STATUS_PILL.interrupted, { label: 'Reprise…', tone: 'warn' })
})

test('projet : retouche, studio et rafraîchissement', () => {
  assert.equal(canEdit(job()), true)
  assert.equal(canEdit(job({ status: 'running' })), false)
  assert.equal(canEdit(job({}, 'running')), false)
  assert.equal(isStudio(job({ status: 'review' })), true)
  assert.equal(isStudio(job({ status: 'done', clips: [clip()] })), true)
  assert.equal(isStudio(job({ status: 'done' })), false)
  assert.equal(isStudio(job({ status: 'error', clips: [clip()] })), false)
  assert.equal(jobPollActive(null), false)
  assert.equal(jobPollActive(job()), false)
  assert.equal(jobPollActive(job({ status: 'queued' })), true)
  assert.equal(jobPollActive(job({ render_active: true })), true)
  assert.equal(jobPollActive(job({ clips: [clip({ status: 'done' }), clip({ status: 'todo' })] })), true)
  assert.equal(jobPollActive(job({ clips: [clip({ status: 'running' })] })), true)
  assert.equal(jobPollActive(job({ clips: [clip({ status: 'error' })] })), false)
  assert.equal(listPollActive([summary('done'), summary('review')]), false)
  assert.equal(listPollActive([summary('done'), summary('running')]), true)
  assert.equal(listPollActive([summary('queued')]), true)
  assert.equal(listPollActive(null), false)
})

const segs: Segment[] = [{ s: 0.05, e: 2, t: 'a' }, { s: 2, e: 5, t: 'b' }, { s: 5, e: 9, t: 'c' }, { s: 9, e: 300, t: 'd' }]

test('clip à la main : choix des phrases dans l’ordre', () => {
  assert.deepEqual(rangePick(null, null, 2), [2, null])
  assert.deepEqual(rangePick(2, null, 0), [0, 2])
  assert.deepEqual(rangePick(0, null, 2), [0, 2])
  assert.deepEqual(rangePick(0, 2, 1), [1, null])
})

test('clip à la main : marges, 3 s à 3 min', () => {
  assert.deepEqual(segmentSpan(segs, 1, 2), { start: 2, end: 9, len: 7 })
  assert.deepEqual(segmentSpan(segs, 1, null), { start: 2, end: 5, len: 3 })
  assert.equal(segmentSpan(segs, null, null), null)
  assert.deepEqual(manualClip(segs, 1, 2, ' Le titre '), { start: 1.92, end: 9.15, title: 'Le titre' })
  assert.deepEqual(manualClip(segs, 0, 1, ''), { start: 0, end: 5.15, title: undefined })
  assert.equal(manualClip(segs, 0, 0, ''), null)
  assert.equal(manualClip(segs, 2, 3, ''), null)
  assert.equal(manualClip(segs, null, null, ''), null)
})

test('phrase déjà dans un clip', () => {
  const clips = [{ start: 2.1, end: 4.8 }]
  assert.equal(segInClip({ s: 2, e: 5, t: '' }, clips), true)
  assert.equal(segInClip({ s: 1.8, e: 5, t: '' }, clips), false)
  assert.equal(segInClip({ s: 2, e: 5.2, t: '' }, clips), false)
  assert.equal(segInClip({ s: 2, e: 5, t: '' }, []), false)
})

test('retouche au bouton : bornes et dixième', () => {
  const c = { start: 10, end: 40 }
  assert.equal(stepperClamp('start', -2, c, 600), 0)
  assert.equal(stepperClamp('start', 38.5, c, 600), 37)
  assert.equal(stepperClamp('start', 12.34, c, 600), 12.3)
  assert.equal(stepperClamp('end', 11, c, 600), 13)
  assert.equal(stepperClamp('end', 700, c, 600), 600)
  assert.equal(stepperClamp('end', 42.06, c, 600), 42.1)
  assert.equal(editLimit(job(), c), 600)
  assert.equal(editLimit(job({ source: { kind: 'upload' }, media: { width: 1, height: 1, duration: 120, has_audio: true } }), c), 120)
  assert.equal(editLimit(job({ source: { kind: 'upload' } }), c), 100)
})

test('série : ordre, nom de fichier, référence, heures', () => {
  const list = [clip({ id: 'a', start: 50, score: 60 }), clip({ id: 'b', start: 10, score: null }), clip({ id: 'c', start: 30, score: 90 })]
  assert.deepEqual(orderClips(list, 'score').map(c => c.id), ['c', 'a', 'b'])
  assert.deepEqual(orderClips(list, 'video').map(c => c.id), ['b', 'c', 'a'])
  assert.deepEqual(list.map(c => c.id), ['a', 'b', 'c'])
  assert.equal(clipFileName('Élan : « le moment » !'), 'élan-le-moment')
  assert.equal(clipFileName(''), 'clip')
  assert.equal(clipFileName('!!!'), 'clip')
  assert.equal(clipFileName('a'.repeat(59) + ' b'), 'a'.repeat(59))
  assert.equal(postRef(JOB_ID, 'c3'), `proto-cut/${JOB_ID}/c3`)
  assert.equal(toMin('07:30'), 450)
  assert.equal(toMin('21:00'), 1260)
  assert.equal(localInput(new Date(2026, 11, 4, 9, 5)), '2026-12-04T09:05')
  const now = new Date(2026, 11, 4, 12, 0)
  assert.equal(notBefore(now).getTime() - now.getTime(), 20 * 60000)
})

test('série : préférences gardées', () => {
  assert.deepEqual(parseSeriesPrefs(null), DEFAULT_SERIES_PREFS)
  assert.deepEqual(parseSeriesPrefs('{"perDay":3,"order":"video","picked":["tiktok:1",2]}'),
    { ...DEFAULT_SERIES_PREFS, perDay: 3, order: 'video', picked: ['tiktok:1'] })
  assert.deepEqual(parseSeriesPrefs('{"from":"7h","perDay":40,"mode":"x"}'), DEFAULT_SERIES_PREFS)
  assert.deepEqual(parseSeriesPrefs('{"from":"08:00","to":"20:00","perDay":2,"order":"chrono","mode":"fill","picked":["youtube:3"]}'),
    { from: '08:00', to: '20:00', perDay: 2, order: 'video', mode: 'fill', picked: ['youtube:3'] }, 'préférences gardées par le site')
})

test('série : ce qui empêche l’envoi', () => {
  const now = new Date(2026, 11, 4, 12, 0)
  const ok = { chosenOrgs: [7, 7], rows: [{ at: new Date(2026, 11, 5, 9, 0) }], from: 420, to: 1260, now }
  assert.deepEqual(seriesProblems(ok), [])
  assert.deepEqual(seriesProblems({ ...ok, chosenOrgs: [] }), [SERIES_PROBLEM.noAccount])
  assert.deepEqual(seriesProblems({ ...ok, rows: [] }), [SERIES_PROBLEM.noClip])
  assert.deepEqual(seriesProblems({ ...ok, to: 420 + 29 }), [SERIES_PROBLEM.range])
  assert.deepEqual(seriesProblems({ ...ok, to: 420 + 30 }), [])
  assert.deepEqual(seriesProblems({ ...ok, chosenOrgs: [7, null] }), [SERIES_PROBLEM.spaces])
  assert.deepEqual(seriesProblems({ ...ok, chosenOrgs: [null, undefined] }), [])
  assert.deepEqual(seriesProblems({ ...ok, rows: [{ at: null }] }), [SERIES_PROBLEM.noSlot])
  assert.deepEqual(seriesProblems({ ...ok, rows: [{ at: new Date(2026, 11, 4, 12, 19) }] }), [SERIES_PROBLEM.tooSoon])
  assert.deepEqual(seriesProblems({ ...ok, rows: [{ at: new Date(2026, 11, 4, 12, 20) }] }), [])
  assert.deepEqual(seriesProblems({ chosenOrgs: ok.chosenOrgs, from: ok.from, to: ok.to, rows: [{ at: new Date(2026, 11, 4, 12, 1) }] }), [], 'sans now (site) : pas de délai imposé')
})

test('coûts : une ligne par modèle puis par outil', () => {
  const rows = costRows({
    usd: 0.5, calls: 4,
    by_model: { 'claude-opus-5-5': { usd: 0.4, calls: 1, input: 12000, output: 800 }, 'modele-x': { usd: 0.1, calls: 3, input: 1, output: 1 } },
    by_tool: { selection: { usd: 0.4, calls: 1 }, idees: { usd: 0.05, calls: 2 }, montage: { usd: 0.05, calls: 1 } },
  }, { montage: 'Montage par calques' })
  assert.deepEqual(rows.map(r => [r.kind, r.label]), [
    ['model', 'Opus 5.5'], ['model', 'modele-x'],
    ['tool', 'Sélection des moments'], ['tool', 'Idées de consignes'], ['tool', 'Montage par calques'],
  ])
  assert.deepEqual(rows[0], { kind: 'model', key: 'claude-opus-5-5', label: 'Opus 5.5', usd: 0.4, calls: 1, input: 12000, output: 800 })
  assert.equal(costRows({ usd: 0, calls: 0, by_model: {}, by_tool: {} }).length, 0)
})

test('cookies.txt : lignes de cookies seulement', () => {
  const text = '# Netscape HTTP Cookie File\r\n\r\n.youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tx\n#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tSID\ty\n   \n# fin'
  assert.deepEqual(cookieLines(text), ['.youtube.com\tTRUE\t/\tTRUE\t0\tPREF\tx', '#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t0\tSID\ty'])
  assert.deepEqual(cookieLines(''), [])
})

const pub = (p: Partial<ClipPublication> = {}): ClipPublication => ({
  state: 'none', published: 0, scheduled: 0, failed: 0, removed: 0, draft: 0, manual: 0, next_at: null, published_at: null,
  platforms: [], ...p,
})

test('publicationParts : rien sans programmation, zéros omis, ordre, singulier et pluriel, tons', () => {
  assert.deepEqual(publicationParts(undefined), [])
  assert.deepEqual(publicationParts(null), [])
  assert.deepEqual(publicationParts({ published: 0, scheduled: 0, failed: 0, none: 5 }), [], 'aucun clip programmé : 5/5 clips seulement')
  assert.deepEqual(publicationParts({ published: 0, scheduled: 3, failed: 0, none: 2 }), [
    { text: '{n} planifiés', vars: { n: 3 }, tone: 'info' },
    { text: '{n} non programmés', vars: { n: 2 }, tone: 'muted' },
  ])
  assert.deepEqual(publicationParts({ published: 2, scheduled: 2, failed: 2, none: 2 }).map(p => [p.text, p.tone]), [
    ['{n} publiés', 'ok'], ['{n} planifiés', 'info'], ['{n} en échec', 'danger'], ['{n} non programmés', 'muted'],
  ])
  assert.deepEqual(publicationParts({ published: 1, scheduled: 1, failed: 1, none: 1 }).map(p => p.text),
    ['{n} publié', '{n} planifié', '{n} en échec', '{n} non programmé'])
  assert.deepEqual(publicationParts({ published: 1, scheduled: 0, failed: 0, none: 0 }), [{ text: '{n} publié', vars: { n: 1 }, tone: 'ok' }])
  assert.deepEqual(publicationParts({ published: 0, scheduled: 0, failed: 1, none: 3 }).map(p => p.text), ['{n} en échec', '{n} non programmés'])
})

test('publicationPill : partiel « Publié n/total », sinon pastille de l’état', () => {
  const partial = pub({ state: 'published', published: 1, scheduled: 1, failed: 1 })
  assert.ok(isPartial(partial))
  assert.deepEqual(publicationPill(partial), { text: 'Publié {n}/{total}', vars: { n: 1, total: 3 }, tone: 'ok' })
  assert.ok(!isPartial(pub({ state: 'published', published: 2 })))
  assert.ok(!isPartial(pub({ state: 'scheduled', scheduled: 1, failed: 1 })))
  for (const state of ['none', 'scheduled', 'published', 'failed'] as const) {
    assert.deepEqual(publicationPill(pub({ state })), { text: PUBLICATION_PILL[state].label, vars: {}, tone: PUBLICATION_PILL[state].tone })
  }
  assert.deepEqual(PUBLICATION_PILL, {
    published: { label: 'Publié', tone: 'ok' }, scheduled: { label: 'Planifié', tone: 'info' },
    failed: { label: 'En échec', tone: 'danger' }, none: { label: 'Non programmé', tone: 'muted' },
  })
  assert.deepEqual(PUBLICATION_MARK, { published: '✓', scheduled: '📅', failed: '⚠', none: '' })
})

test('publicationShown : « Non programmé » sur un clip créé seulement, autre état quel que soit le statut', () => {
  assert.ok(publicationShown({ status: 'done', publication: pub() }))
  assert.ok(!publicationShown({ status: 'draft', publication: pub() }))
  assert.ok(publicationShown({ status: 'draft', publication: pub({ state: 'scheduled', scheduled: 1 }) }))
  assert.ok(!publicationShown({ status: 'done' }), 'API sans état de publication : rien')
})

test('publicationLine : une ligne par état, à la main, plateformes', () => {
  assert.equal(publicationLine(undefined), null)
  assert.equal(publicationLine(pub()), null)
  const at = '2026-12-05T09:00:00Z'
  assert.deepEqual(publicationLine(pub({ state: 'scheduled', scheduled: 2, next_at: at, platforms: ['instagram', 'youtube'] })),
    { text: 'Programmé le {date} · {platforms}', vars: { platforms: 'Instagram, YouTube' }, tone: 'info', at })
  assert.deepEqual(publicationLine(pub({ state: 'scheduled', scheduled: 1, next_at: at })),
    { text: 'Programmé le {date}', vars: {}, tone: 'info', at })
  assert.deepEqual(publicationLine(pub({ state: 'scheduled', scheduled: 1, next_at: at, platforms: ['youtube'] }))?.vars, { platforms: 'YouTube' })
  assert.deepEqual(publicationLine(pub({ state: 'scheduled', scheduled: 1, next_at: at, platforms: ['mastodon'] }))?.vars,
    { platforms: 'mastodon' }, 'plateforme inconnue gardée telle quelle')
  assert.deepEqual(publicationLine(pub({ state: 'scheduled', scheduled: 2, manual: 2, platforms: ['tiktok'] })),
    { text: 'À terminer à la main dans le planning', vars: {}, tone: 'info', at: null })
  assert.equal(publicationLine(pub({ state: 'scheduled', scheduled: 2, manual: 1, next_at: at }))?.at, at)
  assert.deepEqual(publicationLine(pub({ state: 'published', published: 1, published_at: at })),
    { text: 'Publié le {date}', vars: {}, tone: 'ok', at })
  assert.deepEqual(publicationLine(pub({ state: 'failed', failed: 1 })),
    { text: 'Échec de la publication : à revoir dans le planning', vars: {}, tone: 'danger', at: null })
})

test('scheduleHint : pourquoi un clip est déjà pris dans le planning', () => {
  const at = '2026-12-05T09:00:00Z'
  assert.deepEqual(scheduleHint(pub({ state: 'scheduled', scheduled: 1, next_at: at })), { text: 'déjà programmé le {day}', at })
  assert.deepEqual(scheduleHint(pub({ state: 'scheduled', scheduled: 1, manual: 1 })), { text: 'à terminer à la main dans le planning', at: null })
  assert.deepEqual(scheduleHint(pub({ state: 'published', published: 1, published_at: at })), { text: 'déjà publié', at: null })
  assert.deepEqual(scheduleHint(pub({ state: 'failed', failed: 1 })), { text: 'en échec dans le planning', at: null })
  assert.deepEqual(scheduleHint(pub({ draft: 1 })), { text: 'en brouillon dans le planning', at: null })
  assert.deepEqual(scheduleHint(pub({ removed: 1 })), { text: 'retiré du planning', at: null })
  assert.deepEqual(scheduleHint(pub({ draft: 1, removed: 2 })), { text: 'en brouillon dans le planning', at: null })
  assert.equal(scheduleHint(pub()), null)
  assert.equal(scheduleHint(undefined), null)
  assert.equal(scheduleHint(null), null)
})
