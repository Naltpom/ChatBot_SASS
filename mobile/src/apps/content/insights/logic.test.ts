import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { SeriesPoint } from '../../../lib/api'
import {
  absoluteUrl, accountState, chartModel, chartSummary, engagement, heatmap, isOwnUrl, nearestIndex, niceStep, share, sumField,
  CHART_PLATFORMS, postsKey, providesMetric, videoFields, videoSorts, viewsCount, viewsTitle, viewsWord, VIEWS_KEYS,
} from './logic.ts'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

test('niceStep', () => {
  assert.equal(niceStep(0.3), 1)
  assert.equal(niceStep(130), 200)
  assert.equal(niceStep(3400), 5000)
  assert.equal(niceStep(7000), 10000)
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

test('accountState', () => {
  assert.equal(accountState({ needs_reconnect: true, mode: 'api', stats: null }).label, 'À reconnecter')
  assert.equal(accountState({ needs_reconnect: false, mode: 'routine', stats: null }).tone, 'muted')
  assert.equal(accountState({ needs_reconnect: false, mode: 'api', stats: null }).tone, 'ok')
})

test('totaux et parts', () => {
  assert.equal(sumField([{ v: 1 }, { v: null }, { v: 3 }], r => r.v), 4)
  assert.equal(sumField([{ v: null }], r => r.v), null)
  assert.equal(engagement({ views: 100, likes: 5, comments: 3, shares: null, saves: 2 }), 0.1)
  assert.equal(engagement({ views: 0, likes: 5, comments: 3, shares: null, saves: 2 }), null)
  assert.equal(share(25, 200), 13)
  assert.equal(share(25, 0), 0)
})

test('URL de l’API', () => {
  assert.equal(absoluteUrl('https://cm.chapote.fr', '/api/cm/assets/3/stream'), 'https://cm.chapote.fr/api/cm/assets/3/stream')
  assert.equal(absoluteUrl('https://cm.chapote.fr/', 'https://x.y/z'), 'https://x.y/z')
  assert.equal(isOwnUrl('https://cm.chapote.fr', 'https://cm.chapote.fr/api/x'), true)
  assert.equal(isOwnUrl('https://cm.chapote.fr', 'https://cm.chapote.fr.evil/api'), false)
})

test('podcast dans Stats et Vidéos : sa ligne et sa colonne, ses écoutes, ni abonnés ni j’aime', () => {
  assert.ok(CHART_PLATFORMS.includes('podcast'))
  assert.deepEqual(CHART_PLATFORMS.slice(-4), ['threads', 'facebook', 'podcast', 'linkedin'])
  assert.equal(viewsWord('podcast'), 'écoutes')
  assert.equal(viewsCount('podcast'), '{n} écoutes')
  assert.equal(viewsTitle('podcast'), 'Écoutes')
  assert.equal(viewsWord('tiktok'), 'vues')
  assert.equal(viewsCount('youtube'), '{n} vues')
  assert.equal(viewsWord('inconnue'), 'vues')
  assert.equal(postsKey('podcast', 3), '{n} épisodes')
  assert.equal(postsKey('podcast', 1), '{n} épisode')
  assert.equal(postsKey('instagram', 2), '{n} vidéos')
  assert.ok(!providesMetric('podcast', 'followers'))
  assert.ok(!providesMetric('podcast', 'likes'))
  assert.ok(providesMetric('instagram', 'followers'))
  assert.ok(providesMetric('inconnue', 'likes'))
  // Fiche d'une vidéo : un podcast seul → « Écoutes » ; avec une vidéo TikTok → « Vues » et les autres chiffres.
  assert.deepEqual(videoFields(['podcast']), [['views', 'Écoutes']])
  assert.deepEqual(videoFields(['tiktok', 'podcast']).map(([f, l]) => `${f}:${l}`), ['views:Vues', 'likes:J’aime', 'comments:Commentaires', 'shares:Partages'])
  assert.deepEqual(videoFields(['threads']).map(([f]) => f), ['views', 'likes', 'comments', 'shares'])
  // Vidéos filtrées sur Podcast : tri par date, écoutes et titre seulement.
  const sorts: ['recent' | 'views' | 'likes' | 'engagement' | 'title', string][] =
    [['recent', 'Date'], ['views', 'Vues'], ['engagement', 'Interactions'], ['likes', 'J’aime'], ['title', 'Titre']]
  const metric = { views: 'views', engagement: 'likes', likes: 'likes' } as const
  assert.deepEqual(videoSorts(sorts, 'podcast', metric), [['recent', 'Date'], ['views', 'Écoutes'], ['title', 'Titre']])
  assert.deepEqual(videoSorts(sorts, '', metric), sorts)
  assert.deepEqual(videoSorts(sorts, 'tiktok', metric), sorts)
})

test('noms des chiffres passés à t() par variable : traduits', () => {
  const dir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2])
  assert.deepEqual([...VIEWS_KEYS, 'J’aime', 'Commentaires', 'Partages'].filter(k => !keys.has(k)), [])
})
