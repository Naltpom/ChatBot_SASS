import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { CalendarItem, Target } from '../api'
import { MEDIA_REMOVED_TEXTS } from '../core/socle/post-preview.ts'
import { cardBlocked, carouselSlides, draftTargets, heldTargetCards, removedView, sheetPostId, slideView, videoPosterSources } from './post-preview-logic.ts'

const preview = { url: '/api/cm/posts/7/preview?v=1', width: 1080, height: 1350 }
const thumbnail = '/api/cm/posts/7/thumbnail'
const itemPath = (i: number) => `/api/cm/posts/7/items/${i}`

test('videoPosterSources : serveur, base, puis miniature de la bibliothèque en dernier', () => {
  assert.deepEqual(videoPosterSources({ thumbnail, preview, assetThumbnail: 'https://drive/t.jpg' }), [thumbnail, preview.url, 'https://drive/t.jpg'])
  assert.deepEqual(videoPosterSources({ thumbnail, preview: null, assetThumbnail: 'https://drive/t.jpg' }), [thumbnail, 'https://drive/t.jpg'])
  assert.deepEqual(videoPosterSources({ thumbnail, assetThumbnail: null }), [thumbnail])
  assert.deepEqual(videoPosterSources({ thumbnail, preview: { ...preview, url: thumbnail }, assetThumbnail: '' }), [thumbnail])
})

test('videoPosterSources : miniature de la plateforme en tout dernier recours', () => {
  const ig = 'https://cdn.instagram/t.jpg'
  assert.deepEqual(videoPosterSources({ thumbnail, preview, assetThumbnail: 'https://drive/t.jpg', platformThumbnail: ig }), [thumbnail, preview.url, 'https://drive/t.jpg', ig])
  assert.deepEqual(videoPosterSources({ thumbnail, platformThumbnail: ig }), [thumbnail, ig])
  assert.deepEqual(videoPosterSources({ thumbnail, platformThumbnail: null }), [thumbnail])
})

test('carouselSlides : diapos triées, perdues sans source ; sans liste, la miniature en base', () => {
  const slides = carouselSlides({
    items: [{ index: 1, mime: 'video/mp4', duration_sec: 4, available: true }, { index: 0, mime: 'image/jpeg', duration_sec: null, available: false }],
    preview, itemPath, thumbnail, alt: 'Titre',
  })
  assert.deepEqual(slides, [{ src: null, mime: 'image/jpeg', alt: 'Titre' }, { src: itemPath(1), mime: 'video/mp4', alt: 'Titre' }])
  assert.deepEqual(carouselSlides({ items: null, preview, itemPath, thumbnail, alt: 'T' }), [{ src: preview.url, mime: 'image/jpeg', alt: 'T' }])
  assert.deepEqual(carouselSlides({ items: [], preview: null, itemPath, thumbnail, alt: 'T' }), [{ src: thumbnail, mime: 'image/jpeg', alt: 'T' }])
})

test('slideView : première diapo perdue → miniature en base avec la mention, sinon « perdue »', () => {
  const lost = { src: null, mime: 'image/jpeg', alt: '' }
  assert.deepEqual(slideView(lost, 0, 0, preview.url), { look: 'still', src: preview.url, lost: true })
  assert.deepEqual(slideView(lost, 0, 0, null), { look: 'missing' })
  assert.deepEqual(slideView(lost, 2, 0, preview.url), { look: 'missing' })
})

test('slideView : seule la diapo vidéo visible monte son lecteur', () => {
  const video = { src: itemPath(0), mime: 'video/mp4', alt: '' }
  assert.deepEqual(slideView(video, 1, 1, preview.url), { look: 'video' })
  assert.deepEqual(slideView(video, 0, 1, preview.url), { look: 'still', src: preview.url, lost: false })
  assert.deepEqual(slideView(video, 2, 1, preview.url), { look: 'video-icon' })
  assert.deepEqual(slideView(video, 0, 1, null), { look: 'video-icon' })
  assert.deepEqual(slideView({ src: itemPath(3), mime: 'image/png', alt: '' }, 3, 0, null), { look: 'image' })
})

const target = (id: number, status: Target['status']): Target => ({
  id, post_id: 7, platform: 'instagram', account_id: id, account_name: `compte ${id}`, scheduled_at: '2026-12-08T10:00:00Z',
  options: {}, status, external_id: null, url: null, fail_reason: null, error_message: null, notice: null,
  published_at: status === 'PUBLISHED' ? '2026-12-07T09:00:00Z' : null, can_edit: true, can_retry: false,
})

test('brouillon mis de côté pour une partie des comptes : barre pour les DRAFT, cartes pour les autres', () => {
  const post = { kind: 'carousel' as const, item_count: 3, targets: [target(1, 'DRAFT'), target(2, 'PUBLISHED'), target(3, 'SCHEDULED'), target(4, 'CANCELLED')] }
  assert.deepEqual(draftTargets(post).map(x => x.id), [1])
  const cards = heldTargetCards(post, 'Titre')
  assert.deepEqual(cards.map(c => [c.id, c.kind, c.at]), [[2, 'target', '2026-12-07T09:00:00Z'], [3, 'target', '2026-12-08T10:00:00Z']])
  assert.equal(cards[0].kind === 'target' && cards[0].title, 'Titre')
  assert.equal(cards[0].post_kind, 'carousel')
  assert.equal(cards[0].item_count, 3)
  assert.deepEqual(heldTargetCards({ targets: [target(1, 'DRAFT')] }, 'T'), [])
})

const removed = { at: '2026-12-01T10:00:00Z', reason: 'rotation' }
const VIDEO = 'Média supprimé : redéposez la vidéo pour la réutiliser.'
const OTHER = 'Média supprimé : recréez la publication pour la réutiliser.'

test('removedView : mention, date et motif ; redépôt pour une vidéo seulement, et à qui peut modifier ; sinon recréer', () => {
  assert.equal(removedView({ media_removed: null, kind: 'video' }, true), null)
  const v = removedView({ media_removed: removed, kind: 'video' }, true)
  assert.equal(v?.label, 'Média supprimé')
  assert.equal(v?.at, removed.at)
  assert.equal(v?.blocked.retry, VIDEO)
  assert.equal(v?.canReupload, true)
  assert.equal(removedView({ media_removed: removed }, true)?.canReupload, true)
  assert.equal(removedView({ media_removed: removed, kind: 'image' }, true)?.canReupload, false)
  assert.equal(removedView({ media_removed: removed, kind: 'carousel' }, true)?.canReupload, false)
  for (const kind of ['image', 'story', 'carousel', 'audio'] as const) assert.equal(removedView({ media_removed: removed, kind }, true)?.blocked.retry, OTHER, kind)
  assert.equal(removedView({ media_removed: removed, kind: 'video' }, false)?.canReupload, false)
  // Refus du serveur sans date : mention quand même.
  assert.equal(removedView({ media_removed: null, blocked_reason: 'media_removed', kind: 'video' }, true)?.at, null)
})

test('cardBlocked : la publication relue prime sur la cible du planning', () => {
  assert.equal(cardBlocked({ media_removed: removed }), VIDEO)
  assert.equal(cardBlocked({ media_removed: null }), null)
  assert.equal(cardBlocked({}), null)
  assert.equal(cardBlocked({ media_removed: removed }, { media_removed: null }), null)
  assert.equal(cardBlocked({ media_removed: null }, { media_removed: removed }), VIDEO)
  assert.equal(cardBlocked({ media_removed: removed, post_kind: 'image' }), OTHER)
  assert.equal(cardBlocked({ media_removed: null }, { media_removed: removed, kind: 'carousel' }), OTHER)
})

test('textes de « Média supprimé » : chaque clé a son anglais', () => {
  const dir = new URL('../lib/i18n/en/', import.meta.url).pathname
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) {
    for (const m of readFileSync(join(dir, f), 'utf8').matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  assert.deepEqual(MEDIA_REMOVED_TEXTS.filter(k => !keys.has(k)), [])
})

const targetItem = (post_id: number, variant_of: number | null): CalendarItem =>
  ({ ...target(post_id, 'SCHEDULED'), post_id, kind: 'target', at: '2026-12-08T10:00:00Z', title: 'Reel', variant_of })
const fetched = (id: number): CalendarItem => ({
  id, kind: 'video', at: '2026-12-08T10:00:00Z', platform: 'instagram', account_id: 1, account_name: null, external_id: `x${id}`,
  title: null, url: null, thumbnail_url: null, published_at: null, duration_sec: null, views: null, likes: null, comments: null,
  shares: null, saves: null, via_chapote: true,
})

test('sheetPostId : version d’essai → sa principale, quelle que soit la cible trouvée en premier', () => {
  assert.equal(sheetPostId([targetItem(43, 42), targetItem(42, null)], 'p42'), 42)
  assert.equal(sheetPostId([fetched(9), targetItem(44, 42)], 'p42'), 42)
  assert.equal(sheetPostId([targetItem(42, null)], 'target-5'), 42)
})

test('sheetPostId : sans cible, la clé « p42 » du groupe ; clé d’un autre regroupement → aucune', () => {
  assert.equal(sheetPostId([fetched(9), fetched(10)], 'p42#1'), 42)
  assert.equal(sheetPostId([fetched(9)], 'p42'), 42)
  assert.equal(sheetPostId([fetched(9)], 't-reel du matin'), undefined)
  assert.equal(sheetPostId([fetched(9)], 'video-9'), undefined)
  assert.equal(sheetPostId([], null), undefined)
})
