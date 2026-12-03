import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Comment, SeriesPoint } from '../../lib/api'
// byVideo, applyChanges, personalize, agentBadge, ruleName, ruleWebOnly : testés avec core/comments.ts
// (shared/cm-core/comments.test.ts).
// niceStep, sumField, interactions, engagement, sharePct : testés avec core/stats.ts ; état d'un compte : stateOf
// (core/accounts.ts).
import {
  chartModel, chartSummary, commentActions, heatmap, isOwnUrl, nearestIndex, sortLabel, dmName, CHART_PLATFORMS,
} from './logic.ts'

const cm = (o: Partial<Comment>): Comment => ({
  id: 1, platform: 'instagram', account_id: 1, account_name: 'a', media_id: 'm1', video_title: 'V1', video_url: null,
  external_id: 'x', parent_id: null, author: 'bob', text: 'hi', like_count: 0, published_at: null, status: 'new',
  reply_text: null, replied_at: null, private_replied_at: null, pending: null, error: null, profile_url: null, dm_url: null, ...o,
})

test('commentActions : une action principale, le reste dans le menu', () => {
  const ig = commentActions(cm({}), false)
  assert.equal(ig.main?.id, 'reply')
  assert.ok(ig.more.some(a => a.id === 'private'))
  assert.ok(ig.more.some(a => a.id === 'hide'))
  const tt = commentActions(cm({ platform: 'tiktok', video_url: 'https://t' }), false)
  assert.equal(tt.main?.id, 'tiktok')
  assert.ok(!tt.more.some(a => a.id === 'hide'))
  const kw = commentActions(cm({ dm_url: 'https://ig.me/m/bob' }), true)
  assert.equal(kw.main?.id, 'private')
  assert.ok(kw.more.some(a => a.id === 'dm'))
  assert.equal(kw.more.find(a => a.id === 'done')?.label, 'Marquer comme contacté')
  const done = commentActions(cm({ status: 'replied', platform: 'youtube' }), false)
  assert.equal(done.main, null)
  assert.ok(done.more.some(a => a.id === 'reopen'))
})

test('commentaires Threads et Facebook : répondre ; réponse privée sur Facebook seulement', () => {
  const th = commentActions(cm({ platform: 'threads' }), false)
  assert.equal(th.main?.id, 'reply')
  assert.ok(!th.more.some(a => a.id === 'private'))
  assert.ok(th.more.some(a => a.id === 'hide'))
  const fb = commentActions(cm({ platform: 'facebook' }), false)
  assert.ok(fb.more.some(a => a.id === 'private'))
  assert.ok(!commentActions(cm({ platform: 'facebook', can_private_reply: false }), false).more.some(a => a.id === 'private'))
  assert.deepEqual(CHART_PLATFORMS.slice(-2), ['threads', 'facebook'])
})

test('dmName : @pseudo sur Instagram, nom affiché sur Messenger', () => {
  assert.equal(dmName('bob', 'instagram'), '@bob')
  assert.equal(dmName('@bob', 'instagram'), '@bob')
  assert.equal(dmName('Marie Curie', 'facebook'), 'Marie Curie')
  assert.equal(dmName(null, 'facebook'), '')
})

const pt = (day: string, tt: number | null, yt: number | null): SeriesPoint =>
  ({ day, views: null, followers: null, by_platform: { tiktok: { views: tt, followers: null }, youtube: { views: yt, followers: null } } })

test('chartModel : départ au premier relevé, empilement, échelle', () => {
  const m = chartModel([pt('2026-01-01', null, null), pt('2026-01-02', 100, 50), pt('2026-01-03', 200, 100)], 'views', 352, 226)
  assert.equal(m.series.length, 2)
  assert.deepEqual(m.platforms, ['tiktok', 'youtube'])
  assert.deepEqual(m.totals, [150, 300])
  assert.equal(m.top, 300)
  assert.deepEqual(m.ticks, [0, 100, 200, 300])
  assert.equal(m.x(0), 44)
  assert.equal(m.x(1), 344)
  assert.equal(m.y(0), 200)
  assert.equal(m.y(300), 12)
  assert.match(m.areas[1].area, /^M.*Z$/)
  assert.equal(chartModel([], 'views', 300, 200).platforms.length, 0)
  assert.equal(chartModel([pt('2026-01-01', null, null)], 'views', 300, 200).series.length, 0)
})

test('nearestIndex', () => {
  const pad = { l: 44, r: 8 }
  assert.equal(nearestIndex(0, 10, 352, pad), 0)
  assert.equal(nearestIndex(400, 10, 352, pad), 9)
  assert.equal(nearestIndex(194, 3, 352, pad), 1)
  assert.equal(nearestIndex(100, 1, 352, pad), 0)
})

test('chartSummary', () => {
  const m = chartModel([pt('2026-01-02', 100, 50), pt('2026-01-03', 200, 100)], 'views', 300, 200)
  assert.equal(chartSummary(m, 'Vues', String, d => d), 'Vues du 2026-01-02 au 2026-01-03 : de 150 à 300, soit +150.')
  assert.equal(chartSummary({ series: [], totals: [] }, 'Vues', String, d => d), 'Vues : pas encore de relevé.')
})

test('heatmap : moyenne par créneau et meilleur créneau', () => {
  const mon9 = new Date(2026, 0, 5, 9, 30).toISOString()   // lundi 9 h 30 (heure locale)
  const sun22 = new Date(2026, 0, 11, 22, 0).toISOString() // dimanche 22 h
  const h = heatmap([
    { platform: 'tiktok', published_at: mon9, views: 100, interactions: 0 },
    { platform: 'tiktok', published_at: mon9, views: 300, interactions: 0 },
    { platform: 'tiktok', published_at: sun22, views: 50, interactions: 0 },
    { platform: 'tiktok', published_at: sun22, views: null, interactions: 0 },
  ])
  assert.equal(h.grid[0][3].n, 2)
  assert.equal(h.grid[0][3].avg, 200)
  assert.equal(h.grid[6][7].n, 1)
  assert.deepEqual(h.best, { d: 0, s: 3, avg: 200 })
  assert.equal(h.grid[0][3].level, 1)
  assert.equal(heatmap([]).empty, true)
})

test('URL de l’API', () => {
  assert.equal(isOwnUrl('https://cm.chapote.fr', 'https://cm.chapote.fr/api/x'), true)
  assert.equal(isOwnUrl('https://cm.chapote.fr', 'https://cm.chapote.fr.evil/api'), false)
  assert.equal(sortLabel('Vues', true, 'desc'), 'Vues ↓')
  assert.equal(sortLabel('Vues', false, 'desc'), 'Vues')
})

test('commentActions : une référence sans valeur bloque réponse privée et copie (mot-clé)', () => {
  const ok = commentActions(cm({ can_private_reply: true }), true)
  assert.equal(ok.main?.id, 'private')
  const blocked = commentActions(cm({ can_private_reply: true, missing_refs: ['url_music'] }), true)
  assert.notEqual(blocked.main?.id, 'private')
  assert.ok(![blocked.main, ...blocked.more].some(a => a && (a.id === 'private' || a.id === 'copy')))
  // Hors mode mot-clé, missing_refs n'a pas d'effet.
  assert.equal(commentActions(cm({ can_private_reply: true, missing_refs: ['url_music'] }), false).more.some(a => a.id === 'private'), true)
  // message: null sans référence manquante (trop long une fois rempli, serveur récent) : bloqué aussi.
  const tooLong = commentActions(cm({ can_private_reply: true, message: null, missing_refs: [] }), true)
  assert.ok(![tooLong.main, ...tooLong.more].some(a => a && (a.id === 'private' || a.id === 'copy')))
  // message absent (serveur plus ancien) : repli sur le modèle, rien n'est bloqué.
  assert.equal(commentActions(cm({ can_private_reply: true }), true).more.some(a => a.id === 'copy'), true)
  assert.equal(commentActions(cm({ can_private_reply: true, message: 'Bonjour' }), true).main?.id, 'private')
})
