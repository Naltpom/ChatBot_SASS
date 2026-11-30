import { test } from 'node:test'
import assert from 'node:assert/strict'
import { availableKinds, facebookFormat, isImageFile, kindAccepts, linkOk, mediaProblems, threadsLength, topicOk } from './compose-kinds.ts'

const KINDS = { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'], carousel: ['threads'] }
const LIMITS = { imageMax: 10 * 2 ** 20, carouselMax: 20, carouselImageMax: 8 * 2 ** 20 }
const f = (name: string, size = 1000, type?: string) => ({ name, size, type })

test('natures acceptées selon /config (ancienne API : vidéo seulement)', () => {
  assert.equal(kindAccepts(KINDS, 'carousel', 'threads'), true)
  assert.equal(kindAccepts(KINDS, 'carousel', 'facebook'), false)
  assert.equal(kindAccepts(KINDS, 'image', 'instagram'), false)
  assert.equal(kindAccepts(undefined, 'video', 'tiktok'), true)
  assert.equal(kindAccepts(undefined, 'text', 'threads'), false)
})

test('natures proposées : celles de mes plateformes, la vidéo toujours', () => {
  assert.deepEqual(availableKinds(KINDS, ['tiktok', 'instagram']), ['video'])
  assert.deepEqual(availableKinds(KINDS, ['tiktok', 'facebook']), ['video', 'image', 'text'])
  assert.deepEqual(availableKinds(KINDS, ['threads']), ['video', 'image', 'text', 'carousel'])
  assert.deepEqual(availableKinds(KINDS, []), ['video'])
})

test('image : une seule, JPEG ou PNG, taille limitée', () => {
  assert.deepEqual(mediaProblems('image', null, [], LIMITS), ['need_image'])
  assert.deepEqual(mediaProblems('image', f('a.gif', 10, 'image/gif'), [], LIMITS), ['image_type'])
  assert.deepEqual(mediaProblems('image', f('a.png', 11 * 2 ** 20, 'image/png'), [], LIMITS), ['image_size'])
  assert.deepEqual(mediaProblems('image', f('a.jpg'), [], LIMITS), [])
  assert.equal(isImageFile(f('photo.JPEG')), true)
})

test('carrousel : 2 à 20 images ou vidéos', () => {
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg')], LIMITS), ['carousel_count'])
  assert.deepEqual(mediaProblems('carousel', null, Array.from({ length: 21 }, (_, i) => f(`${i}.jpg`)), LIMITS), ['carousel_count'])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg'), f('b.mp4', 10, 'video/mp4')], LIMITS), [])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg'), f('b.txt', 10, 'text/plain')], LIMITS), ['carousel_type'])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg', 9 * 2 ** 20), f('b.png')], LIMITS), ['carousel_image_size'])
  assert.deepEqual(mediaProblems('text', null, [], LIMITS), [])
})

test('Threads : longueur (un emoji compte pour plusieurs), sujet, lien', () => {
  assert.equal(threadsLength('Bonjour é'), 9)
  assert.equal(threadsLength('🎹'), 4)
  assert.equal(threadsLength('☀'), 3)
  assert.equal(topicOk('#cuisine'), true)
  assert.equal(topicOk('a.b'), false)
  assert.equal(topicOk('x'.repeat(51)), false)
  assert.equal(linkOk(''), true)
  assert.equal(linkOk('https://chapote.fr/a'), true)
  assert.equal(linkOk('http://chapote.fr'), false)
})

test('Facebook : Reel de 3 à 90 s en automatique, sinon vidéo', () => {
  assert.equal(facebookFormat('auto', 30), 'reel')
  assert.equal(facebookFormat('auto', 120), 'video')
  assert.equal(facebookFormat('auto', null), null)
  assert.equal(facebookFormat('video', 30), 'video')
})
