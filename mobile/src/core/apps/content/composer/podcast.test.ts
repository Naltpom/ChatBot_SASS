// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/podcast.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  APPLE_CATEGORIES, CATEGORY_FR, DIRECTORIES, audioFileKind, categoriesProblems, categoryLabel, episodeProblems, feedUrl,
  formatDuration, imageSideOk, listingUrlOk, showProblems, slugify, slugOk,
} from './podcast.ts'

const SHOW = {
  title: 'Contes d’automne', description: 'Les contes de Grimm, lus en entier.', author: 'Chapote',
  owner_email: 'podcast@chapote.fr', language: 'fr', categories: [['Kids & Family', 'Stories for Kids']] as [string, string | null][],
}

test('adresse du flux : tirée du titre, mêmes règles que le serveur', () => {
  assert.equal(slugify('Contes d’automne'), 'contes-d-automne')
  assert.equal(slugify('  Éte À la Plage !! '), 'ete-a-la-plage')
  assert.equal(slugify('ab'), 'ab-podcast')
  assert.ok(slugify('x'.repeat(100)).length <= 60)
  assert.ok(slugOk('contes-d-automne'))
  assert.ok(!slugOk('-contes'))
  assert.ok(!slugOk('ab'))
  assert.ok(!slugOk('Contes'.toUpperCase() + ' x'))
  assert.equal(feedUrl('https://cm.chapote.fr/', 'contes'), 'https://cm.chapote.fr/podcast/contes.xml')
})

test('émission : champs obligatoires d’Apple et Spotify', () => {
  assert.deepEqual(showProblems(SHOW), [])
  assert.deepEqual(showProblems({ ...SHOW, title: ' ', owner_email: 'pas-un-mail', categories: [] }),
    ['title', 'owner_email', 'categories_empty'])
  assert.deepEqual(showProblems({ ...SHOW, slug: 'A B' }), ['slug'])
  assert.deepEqual(showProblems({ ...SHOW, website: 'javascript:alert(1)' }), ['website'])
  assert.deepEqual(showProblems({ ...SHOW, language: 'français' }), ['language'])
})

test('catégories : liste officielle d’Apple, 3 au plus, sans doublon', () => {
  assert.equal(Object.keys(APPLE_CATEGORIES).length, 19)
  assert.ok(APPLE_CATEGORIES['Fiction'].includes('Drama'))
  assert.deepEqual(APPLE_CATEGORIES['True Crime'], [])
  assert.ok(Object.keys(APPLE_CATEGORIES).every(c => CATEGORY_FR[c]))
  assert.deepEqual(categoriesProblems([['Fiction', 'Cooking']]), ['categories_unknown'])
  assert.deepEqual(categoriesProblems([['Fiction', null], ['Fiction', null]]), ['categories_duplicate'])
  assert.deepEqual(categoriesProblems([['Arts', null], ['History', null], ['Music', null], ['News', null]]), ['categories_too_many'])
  assert.equal(categoryLabel(['Kids & Family', 'Stories for Kids']), 'Enfants et famille › Histoires pour enfants')
  assert.equal(categoryLabel(['Kids & Family', 'Stories for Kids'], 'en'), 'Kids & Family › Stories for Kids')
})

test('épisode : titre, description, numéros', () => {
  assert.deepEqual(episodeProblems({ title: 'Le loup', description: 'Un conte.' }), [])
  assert.deepEqual(episodeProblems({ title: '', description: '', episode_number: 0 }), ['title', 'description', 'number'])
  assert.deepEqual(episodeProblems({ title: 'a', description: 'b', season_number: 1.5 }), ['number'])
})

test('fichiers, image, durée, plateformes', () => {
  assert.equal(audioFileKind({ name: 'episode.MP3' }), 'audio')
  assert.equal(audioFileKind({ name: 'video.mp4', type: 'video/mp4' }), 'video')
  assert.equal(audioFileKind({ name: 'notes.txt', type: 'text/plain' }), null)
  assert.ok(imageSideOk(1400, 1400) && imageSideOk(3000, 3000))
  assert.ok(!imageSideOk(1399, 1399) && !imageSideOk(1500, 1600) && !imageSideOk(3001, 3001))
  assert.equal(formatDuration(42), '42 s')
  assert.equal(formatDuration(187), '3:07')
  assert.equal(formatDuration(3723), '1:02:03')
  assert.equal(formatDuration(null), '—')
  assert.deepEqual(DIRECTORIES.map(d => d.id), ['spotify', 'apple', 'deezer', 'amazon', 'youtube', 'podcastindex'])
  assert.ok(DIRECTORIES.every(d => d.url.startsWith('https://') && d.steps.length >= 3))
  assert.ok(listingUrlOk('https://open.spotify.com/show/abc'))
  assert.ok(!listingUrlOk('http://open.spotify.com/show/abc'))
})
