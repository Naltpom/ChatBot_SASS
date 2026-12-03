// FICHIER COPIÉ depuis shared/cm-core/compose-kinds.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Natures d'une publication et limites du contenu : cas du site (cm/src/compose-kinds.test.ts) et de l'app
// (mobile/src/features/planning/meta.test.ts, lib/platforms.test.ts), réunis ici.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  availableKinds, carouselRange, facebookFormat, isImageFile, isVideoFile, kindAccepts, kindProblem, linkOk, mediaLimits, mediaProblemText,
  mediaProblems, offeredKinds, platformLimits, topicOk,
} from './compose-kinds.ts'
import { fill } from './i18n.ts'
import { PLATFORM_IDS, threadsLength } from './platforms.ts'

// Traduction française (pas nommée `t` : i18n:check lirait ses appels comme des textes).
const tr = fill
const KINDS = { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'], carousel: ['threads'] } as const
const LIMITS = { imageMax: 10 * 2 ** 20, carouselMax: 20, carouselImageMax: 8 * 2 ** 20 }
const f = (name: string, size = 1000, type?: string) => ({ name, size, type })
const acc = (platform: string, o: Record<string, unknown> = {}) => ({ platform, can_publish: true, role: 'admin', ...o })

test('natures acceptées selon /config, sinon celles du registre', () => {
  assert.equal(kindAccepts(KINDS, 'carousel', 'threads'), true)
  assert.equal(kindAccepts(KINDS, 'carousel', 'facebook'), false)
  assert.equal(kindAccepts(KINDS, 'image', 'instagram'), false)
  assert.equal(kindAccepts({ video: ['tiktok'] }, 'text', 'threads'), true)   // nature absente de post_kinds : registre
  // Sans post_kinds (serveur plus ancien) : le registre, identique à l'ancien repli de l'app.
  for (const [kind, list] of Object.entries(KINDS))
    assert.deepEqual(PLATFORM_IDS.filter(p => kindAccepts(undefined, kind as 'video', p)), list, kind)
  assert.equal(kindAccepts(null, 'video', 'myspace'), false)
})

test('natures proposées : celles de mes plateformes, la vidéo toujours', () => {
  assert.deepEqual(availableKinds(KINDS, ['tiktok', 'instagram']), ['video'])
  assert.deepEqual(availableKinds(KINDS, ['tiktok', 'facebook']), ['video', 'image', 'text'])
  assert.deepEqual(availableKinds(KINDS, ['threads']), ['video', 'image', 'text', 'carousel'])
  assert.deepEqual(availableKinds(KINDS, []), ['video'])
  // Comptes : seuls ceux où l'on peut publier comptent (lecture seule ou à reconnecter : rien de plus proposé).
  assert.deepEqual(offeredKinds(KINDS, [acc('tiktok'), acc('facebook')]), ['video', 'image', 'text'])
  assert.deepEqual(offeredKinds(KINDS, [acc('tiktok'), acc('threads', { role: 'viewer' })]), ['video'])
  assert.deepEqual(offeredKinds(KINDS, [acc('threads', { can_publish: false })]), ['video'])
})

test('nature refusée par un réseau : une phrase', () => {
  assert.equal(kindProblem(KINDS, 'text', 'tiktok', tr), 'Pas de « Texte » sur TikTok')
  assert.equal(kindProblem(KINDS, 'carousel', 'facebook', tr), 'Pas de « Carrousel » sur Facebook')
  assert.equal(kindProblem(KINDS, 'image', 'threads', tr), null)
})

test('limites : la plus large des réseaux, carrousel de 2 à 20', () => {
  assert.deepEqual(mediaLimits(null), { imageMax: 10 * 2 ** 20, carouselMax: 20, carouselImageMax: 8 * 2 ** 20 })
  assert.deepEqual(mediaLimits({ threads_image_max_bytes: 5, facebook_image_max_bytes: 3, threads_carousel_max: 12 } as never),
    { imageMax: 5, carouselMax: 12, carouselImageMax: 5 })
  assert.deepEqual(carouselRange(null), [2, 20])
  assert.deepEqual(carouselRange({ threads_carousel_max: 10 } as never), [2, 10])
  assert.deepEqual(platformLimits('tiktok', null), {})
  assert.equal(platformLimits('facebook', null).imageMax, 10 * 2 ** 20)
})

test('image : une seule, JPEG ou PNG, taille limitée', () => {
  assert.deepEqual(mediaProblems('image', null, [], LIMITS), ['need_image'])
  assert.deepEqual(mediaProblems('image', f('a.gif', 10, 'image/gif'), [], LIMITS), ['image_type'])
  assert.deepEqual(mediaProblems('image', f('a.png', 11 * 2 ** 20, 'image/png'), [], LIMITS), ['image_size'])
  assert.deepEqual(mediaProblems('image', f('a.jpg'), [], LIMITS), [])
  assert.equal(isImageFile(f('photo.JPEG')), true)
  assert.equal(isImageFile(f('photo.heic')), false)
  assert.equal(isVideoFile(f('clip.MOV')), true)
  assert.equal(isVideoFile(f('x', 1, 'video/webm')), false)
})

test('carrousel : 2 à 20 images ou vidéos', () => {
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg')], LIMITS), ['carousel_count'])
  assert.deepEqual(mediaProblems('carousel', null, Array.from({ length: 21 }, (_, i) => f(`${i}.jpg`)), LIMITS), ['carousel_count'])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg'), f('b.mp4', 10, 'video/mp4')], LIMITS), [])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg'), f('b.txt', 10, 'text/plain')], LIMITS), ['carousel_type'])
  assert.deepEqual(mediaProblems('carousel', null, [f('a.jpg', 9 * 2 ** 20), f('b.png')], LIMITS), ['carousel_image_size'])
  assert.deepEqual(mediaProblems('text', null, [], LIMITS), [])
})

test('problèmes du contenu → phrases du site', () => {
  const size = (n: number) => `${n} o`
  assert.equal(mediaProblemText('carousel_count', LIMITS, tr, size), 'Un carrousel compte de 2 à 20 images ou vidéos.')
  assert.equal(mediaProblemText('image_size', { ...LIMITS, imageMax: 5 }, tr, size), 'Image trop lourde (5 o au plus).')
  assert.equal(mediaProblemText('need_image', LIMITS, tr, size), 'Choisissez une image.')
})

test('Threads : longueur (un emoji compte pour plusieurs), sujet, lien', () => {
  assert.equal(threadsLength('Bonjour é'), 9)
  assert.equal(threadsLength('🎹'), 4)
  assert.equal(topicOk('#cuisine'), true)
  assert.equal(topicOk('a.b'), false)
  assert.equal(topicOk('a & b'), false)
  assert.equal(topicOk('x'.repeat(51)), false)
  assert.equal(linkOk(''), true)
  assert.equal(linkOk('https://chapote.fr/a'), true)
  assert.equal(linkOk('http://chapote.fr'), false)
  assert.equal(linkOk('chapote.fr'), false)
  assert.equal(linkOk('https://.chapote.fr'), false)
})

test('Facebook : Reel de 3 à 90 s en automatique, sinon vidéo', () => {
  assert.equal(facebookFormat('auto', 30), 'reel')
  assert.equal(facebookFormat('auto', 2), 'video')
  assert.equal(facebookFormat('auto', 120), 'video')
  assert.equal(facebookFormat('auto', null), null)
  assert.equal(facebookFormat('video', 30), 'video')
})
