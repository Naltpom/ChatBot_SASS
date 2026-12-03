// FICHIER COPIÉ depuis shared/cm-core/stats.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  breakdownMode, engagement, gainsByPlatform, insights, insightTarget, interactions, niceStep, overviewDays, periodText, sharePct,
  slotGrid, slotText, splitIdle, splitPeriods, sumField, sumGained, trend, trendText, type PointLike, type Tr,
} from './stats.ts'

// Traduction factice : remplace les {valeurs}, comme les deux projets.
const t: Tr = (k, v = {}) => k.replace(/\{(\w+)\}/g, (_, n) => String(v[n] ?? ''))
const fmt = (n: number | null | undefined) => (n == null ? '—' : String(n))
const day = (i: number, views: number | null, followers: number | null = null, by: PointLike['by_platform'] = {}): PointLike =>
  ({ day: `2026-11-${String(i + 1).padStart(2, '0')}`, views_gained: views, followers_gained: followers, by_platform: by })

test('périodes : 2 périodes demandées tant qu\'elles tiennent dans un an', () => {
  assert.equal(overviewDays(7), 14)
  assert.equal(overviewDays(90), 180)
  assert.equal(overviewDays(365), 365)
})

test('périodes : séparation, veille ignorée, période d\'avant absente si la série est courte', () => {
  const series = Array.from({ length: 15 }, (_, i) => day(i, i < 8 ? 10 : 20))   // 2 × 7 jours + la veille
  const { current, previous } = splitPeriods(series, 7)
  assert.equal(current.length, 8)
  assert.equal(previous?.length, 6)
  assert.equal(sumGained(current, 'views_gained', true), 140)
  assert.equal(sumGained(previous!, 'views_gained'), 60)
  assert.equal(splitPeriods(series.slice(-8), 7).previous, null)
  assert.equal(sumGained([day(0, null)], 'views_gained'), null)
})

test('évolution : relative, inconnue sans base, texte signé', () => {
  assert.equal(trend(120, 100), 0.2)
  assert.equal(trend(80, -100), 1.8)
  assert.equal(trend(5, 0), null)
  assert.equal(trend(null, 10), null)
  assert.equal(trendText(0.2, 'fr-FR'), '+20 %')
  assert.equal(trendText(-0.034, 'fr-FR'), '−3,4 %')
})

test('gains par plateforme : la veille ne compte pas, total des vues', () => {
  const series = [
    day(0, 999, 0, { tiktok: { views_gained: 999, followers_gained: 9 } }),
    day(1, 30, 2, { tiktok: { views_gained: 10, followers_gained: 1 }, instagram: { views_gained: 20, followers_gained: null } }),
    day(2, 30, 1, { tiktok: { views_gained: 30, followers_gained: 1 } }),
  ]
  const { gains, total } = gainsByPlatform(series)
  assert.deepEqual(gains.tiktok, { views: 40, followers: 2 })
  assert.deepEqual(gains.instagram, { views: 20, followers: null })
  assert.equal(total, 60)
})

test('créneaux : moyenne par case, meilleur créneau avec au moins 2 vidéos dès 10 relevées', () => {
  // Lundi 10 h (tranche 9 h) : 2 vidéos à 100 ; mardi 22 h : 1 vidéo à 1 000 ; 8 vidéos à 10 le mercredi.
  const at = (d: number, h: number) => new Date(2026, 10, 2 + d, h).toISOString()
  const posts = [{ published_at: at(0, 10), views: 100 }, { published_at: at(0, 11), views: 100 }, { published_at: at(1, 22), views: 1000 },
    ...Array.from({ length: 8 }, () => ({ published_at: at(2, 15), views: 10 })), { published_at: at(3, 1), views: null }]
  const g = slotGrid(posts)
  assert.equal(g.count, 11)
  assert.deepEqual(g.best, { d: 0, s: 3, avg: 100 })          // la vidéo seule du mardi ne gagne pas
  assert.equal(g.grid[1][7].level, 1)
  assert.equal(slotText(t, g.best!), 'lundi entre 9 h et 12 h')
  const few = slotGrid(posts.slice(0, 3))
  assert.deepEqual(few.best, { d: 1, s: 7, avg: 1000 })          // moins de 10 vidéos : le meilleur tout court
  assert.ok(slotGrid([]).empty)
})

test('résumé : une phrase, au singulier comme au pluriel', () => {
  assert.equal(periodText(t, fmt, 30, { posts: 12, views: 450, followers_delta: -3 }, 3),
    'Ces 30 derniers jours : 12 vidéos publiées sur 3 réseaux, 450 vues, −3 abonnés.')
  assert.equal(periodText(t, fmt, 365, { posts: 0, views: null, followers_delta: null }, 0), 'Cette année : aucune vidéo publiée pour l’instant.')
  assert.equal(periodText(t, fmt, 7, { posts: 1, views: null, followers_delta: null }, 1), 'Ces 7 derniers jours : 1 vidéo publiée.')
})

test('à retenir : chaque constat a son seuil, 4 au plus', () => {
  const at = (h: number) => new Date(2026, 10, 1, h).toISOString()
  const posts = [...Array.from({ length: 3 }, () => ({ published_at: at(20), views: 900 })), ...Array.from({ length: 9 }, () => ({ published_at: at(8), views: 100 }))]
  const all = insights(t, fmt, fmt, {
    days: 30, slots: slotGrid(posts), gainedTotal: 100,
    top: { id: 7, title: 'Recette', account_name: 'Chapote', platform: 'tiktok', views: 1200 },
    gains: { tiktok: { views: 80, followers: null }, instagram: { views: 20, followers: null } },
    accounts: [{ name: 'A', posts: 3, followers_delta: 5 }, { name: 'B', posts: 0, followers_delta: 40 }, { name: 'C', posts: 0, followers_delta: null }],
    platformLabel: p => p.toUpperCase(),
  })
  assert.deepEqual(all.map(i => i.kind), ['best_video', 'best_slot', 'platform_share', 'grower'])
  assert.equal(all[0].to, 'video:7')
  assert.equal(all[2].parts[0].text, 'TIKTOK')
  assert.equal(all[3].parts[1].text, 'B')
  // Un seul compte, une seule plateforme, pas de créneau marqué : seulement la meilleure vidéo.
  const one = insights(t, fmt, fmt, { days: 7, slots: slotGrid([]), gainedTotal: 0, top: { id: 1, title: null, account_name: null, platform: 'youtube', views: 3 },
    gains: {}, accounts: [{ name: 'A', posts: 0, followers_delta: 9 }], platformLabel: p => p })
  assert.deepEqual(one.map(i => i.kind), ['best_video'])
  // Comptes sans publication (plusieurs comptes) : mène au planning.
  const idle = insights(t, fmt, fmt, { days: 7, slots: slotGrid([]), gainedTotal: 0, top: null, gains: {},
    accounts: [{ name: 'A', posts: 0, followers_delta: null }, { name: 'B', posts: 0, followers_delta: null }], platformLabel: p => p })
  assert.deepEqual(idle.map(i => [i.kind, i.to, i.parts[0].text]), [['idle', 'planning', '2 comptes n’ont rien publié en 7 jours.']])
})

test('par groupe dès 2 groupes ; lignes sans publication à part', () => {
  assert.equal(breakdownMode(1, 'groups'), 'accounts')
  assert.equal(breakdownMode(3, null), 'groups')
  assert.equal(breakdownMode(3, 'accounts'), 'accounts')
  const { active, idle } = splitIdle([{ posts: 2 }, { posts: 0 }, { posts: 1 }])
  assert.equal(active.length, 2)
  assert.equal(idle.length, 1)
})

test('graduations : pas rond (1, 2, 5 × 10ⁿ), au moins 1', () => {
  assert.equal(niceStep(0.3), 1)
  assert.equal(niceStep(130), 200)
  assert.equal(niceStep(3400), 5000)
  assert.equal(niceStep(7000), 10000)
  assert.equal(niceStep(-50), 1)                                // écart nul ou négatif (courbe plate du site)
})

test('vidéos : totaux, interactions, engagement et parts', () => {
  assert.equal(sumField([{ v: 1 }, { v: null }, { v: 3 }], r => r.v), 4)
  assert.equal(sumField([{ v: null }], r => r.v), null)
  assert.equal(sumField([], (r: { v: number }) => r.v), null)
  assert.equal(interactions({ views: 100, likes: 5, comments: 3, shares: null, saves: 2 }), 10)
  assert.equal(engagement({ views: 100, likes: 5, comments: 3, shares: null, saves: 2 }), 0.1)
  assert.equal(engagement({ views: 0, likes: 5, comments: 3, shares: null, saves: 2 }), null)
  assert.equal(sharePct(25, 200), 13)
  assert.equal(sharePct(null, 200), 0)
  assert.equal(sharePct(25, 0), 0)
})

test('« À retenir » : destination d’une ligne', () => {
  assert.deepEqual(insightTarget('planning'), { kind: 'planning' })
  assert.deepEqual(insightTarget('video:12'), { kind: 'video', id: '12' })
  assert.equal(insightTarget(undefined), null)
  assert.equal(insightTarget('compte:3'), null)
})
