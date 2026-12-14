import { test } from 'node:test'
import assert from 'node:assert/strict'
import { accountAccepts, availableKinds, DOCUMENT_ACCEPT, facebookFormat, isAudioFile, isImageFile, isPdfFile, isWebpFile, KIND_LABEL, kindAccepts, linkOk, mediaProblems, storyDurationOk, topicOk } from './compose-kinds.ts'
import { isThreadsTextKind, THREADS_TEXT_KINDS } from '../../../core/apps/content/composer/threads-kinds.ts'
import { kindLabel, POST_KIND_ORDER } from '../../../core/apps/content/composer/post-kinds.ts'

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

test('nature fermée pour la personne ([] dans post_kinds) : plus proposée, la vidéo toujours', () => {
  const closed = { ...KINDS, image: [], carousel: [], poll: [] }
  assert.deepEqual(availableKinds(closed, ['threads', 'facebook'], ['poll']), ['video', 'text'])
  assert.equal(kindAccepts(closed, 'image', 'facebook'), false)
  assert.deepEqual(availableKinds({ ...KINDS, video: [] }, ['tiktok']), ['video'])
})

test('son : proposé seulement quand /config.post_kinds.audio le dit, pour ses plateformes', () => {
  const withAudio = { ...KINDS, video: [...KINDS.video, 'podcast'], audio: ['podcast'] }
  assert.deepEqual(availableKinds(withAudio, ['tiktok', 'podcast']), ['video', 'audio'])
  assert.deepEqual(availableKinds(withAudio, ['tiktok', 'facebook']), ['video', 'image', 'text'])
  assert.deepEqual(availableKinds(KINDS, ['podcast']), ['video'])
  assert.deepEqual(availableKinds(undefined, ['podcast']), ['video'])
  assert.equal(kindAccepts(withAudio, 'audio', 'instagram'), false)
  assert.equal(kindAccepts(withAudio, 'video', 'podcast'), true)
})

test('podcast : avec une vidéo, l’émission est proposée ; en nature son, seules les émissions', () => {
  const withAudio = { ...KINDS, video: [...KINDS.video, 'podcast'], audio: ['podcast'] }
  const mine = [{ platform: 'tiktok' }, { platform: 'instagram', mode: 'api' }, { platform: 'facebook' }, { platform: 'podcast' }]
  assert.deepEqual(mine.filter(a => accountAccepts(withAudio, 'video', a)).map(a => a.platform), ['tiktok', 'instagram', 'facebook', 'podcast'])
  assert.deepEqual(mine.filter(a => accountAccepts(withAudio, 'audio', a)).map(a => a.platform), ['podcast'])
  assert.equal(accountAccepts(withAudio, 'image', { platform: 'podcast' }), false)
})

test('son : un MP3 ou un M4A en nature son ; un son refusé hors de la nature son', () => {
  assert.deepEqual(mediaProblems('audio', null, [], LIMITS), ['need_audio'])
  assert.deepEqual(mediaProblems('audio', f('episode.mp3', 10, 'audio/mpeg'), [], LIMITS), [])
  assert.deepEqual(mediaProblems('audio', f('episode.m4a', 10, 'audio/x-m4a'), [], LIMITS), [])
  assert.deepEqual(mediaProblems('audio', f('episode.M4A', 10), [], LIMITS), [])
  assert.deepEqual(mediaProblems('audio', f('episode.wav', 10, 'audio/wav'), [], LIMITS), ['audio_type'])
  assert.deepEqual(mediaProblems('audio', f('clip.mp4', 10, 'video/mp4'), [], LIMITS), ['audio_type'])
  assert.deepEqual(mediaProblems('video', f('episode.mp3', 10, 'audio/mpeg'), [], LIMITS), ['audio_kind'])
  assert.deepEqual(mediaProblems('video', f('episode.ogg', 10, 'audio/ogg'), [], LIMITS), ['audio_kind'])
  assert.deepEqual(mediaProblems('video', f('clip.mp4', 10, 'video/mp4'), [], LIMITS), [])
  assert.deepEqual(mediaProblems('image', f('episode.mp3', 10, 'audio/mpeg'), [], LIMITS), ['image_type'])
  assert.deepEqual(mediaProblems('story', f('episode.mp3', 10, 'audio/mpeg'), [], LIMITS), ['story_type'])
  assert.equal(isAudioFile(f('a.mp3')), true)
  assert.equal(isAudioFile(f('a.mp4', 1, 'video/mp4')), false)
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

test('Threads : sujet, lien', () => {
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

// Instagram : photo, carrousel et story (user story 48).
const KINDS_IG = { ...KINDS, image: ['instagram', 'threads', 'facebook'], carousel: ['instagram', 'threads'], story: ['instagram'] }

test('Instagram : photo, carrousel et story annoncés par /config ; la routine garde le Reel seulement', () => {
  assert.deepEqual(availableKinds(KINDS_IG, ['instagram']), ['video', 'image', 'carousel', 'story'])
  assert.deepEqual(availableKinds(KINDS_IG, ['tiktok', 'youtube']), ['video'])
  // Serveur plus ancien (post_kinds sans story) : jamais proposée.
  assert.deepEqual(availableKinds(KINDS, ['instagram', 'threads']), ['video', 'image', 'text', 'carousel'])
  assert.equal(accountAccepts(KINDS_IG, 'story', { platform: 'instagram', mode: 'api' }), true)
  assert.equal(accountAccepts(KINDS_IG, 'story', { platform: 'instagram', mode: 'routine' }), false)
  assert.equal(accountAccepts(KINDS_IG, 'video', { platform: 'instagram', mode: 'routine' }), true)
  assert.equal(accountAccepts(KINDS_IG, 'story', { platform: 'threads' }), false)
  assert.deepEqual(availableKinds(KINDS_IG, [{ platform: 'instagram', mode: 'routine' }]), ['video'])
})

test('story : une photo ou une vidéo ; WebP reconnu (Instagram seulement)', () => {
  assert.deepEqual(mediaProblems('story', null, [], LIMITS), ['need_story'])
  assert.deepEqual(mediaProblems('story', f('a.gif', 10, 'image/gif'), [], LIMITS), ['story_type'])
  assert.deepEqual(mediaProblems('story', f('a.webp', 10, 'image/webp'), [], LIMITS), [])
  assert.deepEqual(mediaProblems('story', f('a.mov', 10, 'video/quicktime'), [], LIMITS), [])
  assert.equal(isWebpFile(f('a.WEBP')), true)
  assert.equal(isImageFile(f('a.webp')), true)
  assert.equal(storyDurationOk(null), true)
  assert.equal(storyDurationOk(2), false)
  assert.equal(storyDurationOk(60), true)
  assert.equal(storyDurationOk(61), false)
})

const KINDS_TEXT = { ...KINDS_IG, video: [...KINDS.video, 'podcast'], audio: ['podcast'], poll: ['threads'], long_text: ['threads'], thread: ['threads'] }

test('natures texte de Threads : jamais proposées sans être demandées, même annoncées par /config', () => {
  assert.deepEqual(availableKinds(KINDS_TEXT, ['threads']), ['video', 'image', 'text', 'carousel'])
  assert.deepEqual(availableKinds(KINDS_TEXT, ['instagram', 'threads', 'podcast']), ['video', 'image', 'text', 'carousel', 'story', 'audio'])
})

test('natures texte de Threads demandées : ajoutées après les autres pour un compte Threads seulement', () => {
  assert.deepEqual(availableKinds(KINDS_TEXT, ['threads'], THREADS_TEXT_KINDS), ['video', 'image', 'text', 'carousel', 'poll', 'long_text', 'thread'])
  assert.deepEqual(availableKinds(KINDS_TEXT, [{ platform: 'threads' }, { platform: 'facebook' }], THREADS_TEXT_KINDS),
    ['video', 'image', 'text', 'carousel', 'poll', 'long_text', 'thread'])
  for (const p of ['facebook', 'tiktok', 'youtube', 'instagram']) {
    assert.deepEqual(availableKinds(KINDS_TEXT, [p], THREADS_TEXT_KINDS).filter(isThreadsTextKind), [], p)
  }
  assert.deepEqual(availableKinds(KINDS_TEXT, [], THREADS_TEXT_KINDS), ['video'])
  assert.deepEqual(availableKinds(KINDS, ['threads'], THREADS_TEXT_KINDS), ['video', 'image', 'text', 'carousel'])
  assert.deepEqual(availableKinds(undefined, ['threads'], THREADS_TEXT_KINDS), ['video'])
})

test('document (LinkedIn) : libellé, PDF seulement, proposé seulement avec un profil LinkedIn', () => {
  const withDoc = { ...KINDS, video: [...KINDS.video, 'linkedin'], image: [...KINDS.image, 'linkedin'], text: [...KINDS.text, 'linkedin'],
    carousel: [...KINDS.carousel, 'linkedin'], document: ['linkedin'] }
  assert.equal(KIND_LABEL.document, 'Document')
  assert.equal(DOCUMENT_ACCEPT, 'application/pdf,.pdf')
  assert.deepEqual(availableKinds(withDoc, ['linkedin']), ['video', 'image', 'text', 'carousel', 'document'])
  assert.deepEqual(availableKinds(withDoc, ['threads', 'facebook']), ['video', 'image', 'text', 'carousel'])
  assert.deepEqual(availableKinds(KINDS, ['linkedin']), ['video'])
  assert.deepEqual(availableKinds(undefined, ['linkedin']), ['video'])
  assert.deepEqual(availableKinds({ ...withDoc, document: [] }, ['linkedin']), ['video', 'image', 'text', 'carousel'])
  assert.equal(kindAccepts(withDoc, 'document', 'threads'), false)
  assert.deepEqual(mediaProblems('document', null, [], LIMITS), ['need_document'])
  assert.deepEqual(mediaProblems('document', f('deck.pdf', 10, 'application/pdf'), [], LIMITS), [])
  assert.deepEqual(mediaProblems('document', f('deck.PDF', 10), [], LIMITS), [])
  assert.deepEqual(mediaProblems('document', f('deck.docx', 10, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'), [], LIMITS), ['document_type'])
  assert.deepEqual(mediaProblems('document', f('a.png', 10, 'image/png'), [], LIMITS), ['document_type'])
  assert.equal(isPdfFile(f('a.pdf', 1, 'application/pdf')), true)
  assert.equal(isPdfFile(f('a.pdf', 1, 'image/png')), false)
})

test('libellés des types : ceux du référentiel, pour chaque type', () => {
  assert.deepEqual(Object.keys(KIND_LABEL), [...POST_KIND_ORDER])
  for (const k of POST_KIND_ORDER) assert.equal(KIND_LABEL[k], kindLabel(k))
  assert.equal(KIND_LABEL.thread, 'Fil de posts')
})
