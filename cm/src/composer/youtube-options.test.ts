import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  captionsProblems, isLongUpload, parsePlaylists, playlistsText, problemsOf, youtubeDefaults, youtubeFromApi, youtubeToApi,
  type CaptionPick, type YouTubeOpts,
} from './youtube-options.ts'

const LONG_CONFIG = { youtube_max_duration_sec: 180, youtube_long_max_duration_sec: 43200, features: { youtube_long: true } }
const SHORT_CONFIG = { youtube_max_duration_sec: 180 }
const opts = (patch: Partial<YouTubeOpts> = {}): YouTubeOpts => ({ ...youtubeDefaults(null), kids: 'no', ...patch })
const caption = (language: string, name: string, size = 1000): CaptionPick => ({ language, file: { name, size } as File })

test('playlists : une par ligne, identifiant « PL… » reconnu, titre sinon', () => {
  assert.deepEqual(parsePlaylists(' Contes en entier \n\nPLabcdefghijklmnop12\nPL court'), [
    { title: 'Contes en entier' }, { id: 'PLabcdefghijklmnop12' }, { title: 'PL court' },
  ])
  assert.equal(playlistsText([{ title: 'Contes' }, { id: 'PLabcdefghijklmnop12' }]), 'Contes\nPLabcdefghijklmnop12')
})

test('vers l’API : options de Studio, playlists de la saisie libre, champs vides à null', () => {
  const api = youtubeToApi(opts({ license: 'creativeCommon', embeddable: false, publicStats: false, recordingDate: '2026-11-30',
    paidPlacement: true, playlistText: 'Contes', firstComment: ' Bonne écoute ', captions: [caption('fr', 'a.srt')] }))
  assert.equal(api.license, 'creativeCommon')
  assert.equal(api.embeddable, false)
  assert.equal(api.public_stats_viewable, false)
  assert.equal(api.recording_date, '2026-11-30')
  assert.equal(api.paid_product_placement, true)
  assert.deepEqual(api.playlists, [{ title: 'Contes' }])
  assert.equal(api.first_comment, 'Bonne écoute')
  assert.equal(api.title, null)
  assert.equal(api.made_for_kids, false)
  assert.equal('captions' in api, false)
  assert.equal('longUploads' in api, false)
})

test('depuis l’API : options reprises, réglages propres au site gardés', () => {
  const base = opts({ captions: [caption('fr', 'a.srt')], longUploads: 'eligible' })
  const o = youtubeFromApi({ title: 'Conte', playlists: [{ id: 'PLabcdefghijklmnop12' }, { title: 'Contes' }], license: 'creativeCommon' }, base)
  assert.equal(o.title, 'Conte')
  assert.equal(o.license, 'creativeCommon')
  assert.equal(o.playlistText, 'PLabcdefghijklmnop12\nContes')
  assert.equal(o.captions.length, 1)
  assert.equal(o.longUploads, 'eligible')
  assert.equal(youtubeFromApi({}, opts({ playlistText: 'Contes' })).playlistText, 'Contes')
})

test('vidéo longue : seulement si le serveur l’accepte et au-delà de la limite des Shorts', () => {
  assert.equal(isLongUpload({ duration: 600, config: LONG_CONFIG }), true)
  assert.equal(isLongUpload({ duration: 120, config: LONG_CONFIG }), false)
  assert.equal(isLongUpload({ duration: 600, config: SHORT_CONFIG }), false)
  assert.equal(isLongUpload({ duration: null, config: LONG_CONFIG }), false)
})

test('format choisi : vidéo à 3 min ou moins, Short refusé au-delà, ignoré sans vidéo longue', () => {
  assert.equal(isLongUpload({ duration: 60, config: LONG_CONFIG, format: 'long' }), true)
  assert.equal(isLongUpload({ duration: 60, config: SHORT_CONFIG, format: 'long' }), false)
  assert.equal(isLongUpload({ duration: 600, config: LONG_CONFIG, format: 'short' }), false)
  assert.deepEqual(problemsOf(opts({ format: 'short' }), { duration: 600, config: LONG_CONFIG }), ['un Short dure 3 min au plus : choisissez « Vidéo ».'])
  assert.deepEqual(problemsOf(opts({ format: 'long' }), { duration: 60, config: LONG_CONFIG }), [])
  assert.equal(youtubeToApi(opts({ format: 'long' })).format, 'long')
  assert.equal(youtubeFromApi({ format: 'short' }, opts()).format, 'short')
})

test('10 min sur une chaîne non relevée : acceptée ; plus de 15 min sur une chaîne non vérifiée : refusée', () => {
  assert.deepEqual(problemsOf(opts(), { duration: 600, config: LONG_CONFIG }), [])
  assert.deepEqual(problemsOf(opts({ longUploads: 'eligible' }), { duration: 16 * 60, config: LONG_CONFIG }),
    ['chaîne YouTube non vérifiée : 15 min au plus (vérification dans YouTube Studio).'])
  assert.deepEqual(problemsOf(opts({ longUploads: 'allowed' }), { duration: 16 * 60, config: LONG_CONFIG }), [])
  assert.deepEqual(problemsOf(opts(), { duration: 600, config: SHORT_CONFIG }), ['vidéo trop longue pour un Short (3 min au plus).'])
})

test('sous-titres : langue obligatoire, une par langue, format et poids', () => {
  assert.deepEqual(captionsProblems([caption('fr', 'a.srt'), caption('en', 'b.VTT')]), [])
  assert.deepEqual(captionsProblems([caption(' ', 'a.srt')]), ['indiquez la langue de chaque fichier de sous-titres.'])
  assert.deepEqual(captionsProblems([caption('fr', 'a.srt'), caption('FR', 'b.srt')]), ['un seul fichier de sous-titres par langue.'])
  assert.deepEqual(captionsProblems([caption('fr', 'a.txt')]), ['sous-titres .srt ou .vtt seulement.'])
  assert.deepEqual(captionsProblems([caption('fr', 'a.srt', 3 * 1024 * 1024)]), ['fichier de sous-titres trop lourd (2 Mo au plus).'])
  assert.deepEqual(problemsOf(opts({ captions: [caption('fr', 'a.txt')] }), { duration: 30, config: LONG_CONFIG }),
    ['sous-titres .srt ou .vtt seulement.'])
})
