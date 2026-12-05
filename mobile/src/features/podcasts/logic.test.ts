import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { PodcastEpisode } from '../../core/podcast.ts'
import {
  AUDIO_PICKER_TYPES, EMPTY_FILE, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE, UNSUPPORTED_FILE, chooseFile, episodeBody, episodeNumberLabel,
  isPreparing, listedDirectories, numberOrNull, partsToSend, pickedName, resumePlan, routeId, sentShare, showImageProblem,
} from './logic.ts'

const MB = 1024 * 1024
const fields = { title: 'T', description: 'D', episode_number: 3, season_number: null, episode_type: 'full' as const }
const at = new Date('2026-12-05T18:30:00Z')

test('corps de l’épisode selon sa sortie', () => {
  assert.deepEqual(episodeBody(fields, 'later', at), { ...fields, publish_at: '2026-12-05T18:30:00.000Z' })
  assert.deepEqual(episodeBody(fields, 'now', at), { ...fields, publish_now: true })
  assert.deepEqual(episodeBody(fields, 'draft', at), { ...fields, publish_at: null })
  assert.equal('publish_at' in episodeBody(fields, 'now', at), false)
})

test('numéros saisis', () => {
  assert.equal(numberOrNull(''), null)
  assert.equal(numberOrNull('  '), null)
  assert.equal(numberOrNull(' 12 '), 12)
  assert.ok(Number.isNaN(numberOrNull('abc')))
})

test('fichiers refusés : texte et PDF', () => {
  assert.deepEqual(chooseFile({ uri: 'file:///a/notes.txt', name: 'notes.txt', size: 10, type: 'text/plain' }), { error: UNSUPPORTED_FILE })
  assert.deepEqual(chooseFile({ uri: 'file:///a/doc.pdf', name: 'doc.pdf', size: 10, type: 'application/pdf' }), { error: UNSUPPORTED_FILE })
  assert.deepEqual(chooseFile({ uri: 'file:///a/x.mp3', name: 'x.mp3', size: 0 }), { error: EMPTY_FILE })
})

test('fichiers acceptés : MP3, M4A, MP4, MOV', () => {
  assert.deepEqual(chooseFile({ uri: 'content://x/1', name: 'ep.mp3', size: 30 * MB, type: 'audio/mpeg' }),
    { kind: 'audio', source: { kind: 'upload', file_name: 'ep.mp3', size: 30 * MB } })
  assert.equal((chooseFile({ uri: 'file:///a/ep.m4a', name: 'ep.m4a', size: 5 }) as { kind: string }).kind, 'audio')
  assert.equal((chooseFile({ uri: 'file:///a/v.mp4', name: 'v.mp4', size: 5 }) as { kind: string }).kind, 'video')
  assert.equal((chooseFile({ uri: 'file:///a/v.MOV', name: 'v.MOV', size: 5 }) as { kind: string }).kind, 'video')
  const gallery = chooseFile({ uri: 'file:///cache/ImagePicker/ab%20c.mov', name: null, size: 5, type: 'video/quicktime' })
  assert.deepEqual(gallery, { kind: 'video', source: { kind: 'upload', file_name: 'ab c.mov', size: 5 } })
  assert.deepEqual(chooseFile({ uri: 'content://media/audio/42', name: 'enregistrement', size: 5, type: 'audio/mpeg' }),
    { kind: 'audio', source: { kind: 'upload', file_name: 'enregistrement', size: 5 } })
})

test('chaque type audio du sélecteur est accepté', () => {
  for (const type of AUDIO_PICKER_TYPES) {
    assert.ok(!chooseFile({ uri: 'content://x/1', name: 'sans-extension', size: 5, type }).error, type)
  }
  assert.ok(AUDIO_PICKER_TYPES.includes('audio/m4a') && AUDIO_PICKER_TYPES.includes('audio/mp4a-latm'))
})

test('nom d’un fichier sans nom', () => {
  assert.equal(pickedName({ uri: 'file:///x/clip.mp4?token=1' }), 'clip.mp4')
  assert.equal(pickedName({ uri: 'file:///x/' }), 'episode')
  assert.equal(pickedName({ uri: 'file:///x/%E0%A4', name: '' }), '%E0%A4')
})

test('30 Mo en morceaux de 8 Mo, puis reprise', () => {
  const up = { part_size: 8 * MB, part_count: 4, received_bytes: 0, size: 30 * MB }
  const all = partsToSend(up)
  assert.deepEqual(all.map(p => p.length), [8 * MB, 8 * MB, 8 * MB, 6 * MB])
  assert.equal(all.at(-1)!.start + all.at(-1)!.length, 30 * MB)
  assert.equal(sentShare(all[0], up.size), 8 / 30)
  assert.equal(sentShare(all[3], up.size), 1)
  assert.deepEqual(partsToSend({ ...up, received_bytes: 16 * MB }).map(p => p.index), [2, 3])
  assert.deepEqual(partsToSend({ ...up, received_bytes: 20 * MB }).map(p => p.index), [2, 3])
  assert.deepEqual(partsToSend({ ...up, received_bytes: 30 * MB }), [])
  assert.equal(sentShare({ index: 0, start: 0, length: 0 }, 0), 1)
})

test('reprise d’un envoi d’après l’épisode relu', () => {
  const up = { part_size: 8 * MB, part_count: 4, received_bytes: 0, size: 30 * MB }
  for (const audio_state of ['processing', 'ready', 'error'] as const) {
    assert.deepEqual(resumePlan({ audio_state, upload: up }), { kind: 'nothing' }, audio_state)
  }
  assert.deepEqual(resumePlan({ audio_state: 'receiving' }), { kind: 'unknown' })
  const full = resumePlan({ audio_state: 'receiving', upload: { ...up, received_bytes: 30 * MB } })
  assert.deepEqual(full, { kind: 'send', upload: { ...up, received_bytes: 30 * MB }, parts: [], share: 1 })
  const middle = resumePlan({ audio_state: 'receiving', upload: { ...up, received_bytes: 16 * MB } })
  assert.equal(middle.kind, 'send')
  if (middle.kind === 'send') {
    assert.deepEqual(middle.parts.map(p => p.index), [2, 3])
    assert.equal(middle.share, 16 / 30)
  }
  assert.equal((resumePlan({ audio_state: 'receiving', upload: up }) as { share: number }).share, 0)
})

test('image de l’émission', () => {
  assert.deepEqual(showImageProblem(null, true), { text: IMAGE_MISSING })
  assert.equal(showImageProblem(null, false), null)
  assert.deepEqual(showImageProblem({ width: 1000, height: 1000 }, true), { text: IMAGE_SIDE, vars: { w: 1000, h: 1000 } })
  assert.equal(showImageProblem({ width: 1400, height: 1400, mimeType: 'image/jpeg' }, true), null)
  assert.equal(showImageProblem({ width: 3000, height: 3000, mimeType: 'image/png' }, false), null)
  assert.equal(showImageProblem({ width: 3000, height: 3000 }, true), null)
  assert.deepEqual(showImageProblem({ width: 3001, height: 3001 }, true), { text: IMAGE_SIDE, vars: { w: 3001, h: 3001 } })
  assert.deepEqual(showImageProblem({ width: 1400, height: 1500 }, true), { text: IMAGE_SIDE, vars: { w: 1400, h: 1500 } })
  assert.deepEqual(showImageProblem({ width: 1400, height: 1400, mimeType: 'image/heic' }, true), { text: IMAGE_TYPE })
  assert.deepEqual(showImageProblem({ width: 1400, height: 1400, fileSize: 9 * MB }, true), { text: IMAGE_HEAVY })
})

test('épisode en préparation', () => {
  const states: PodcastEpisode['state'][] = ['draft', 'scheduled', 'published', 'receiving', 'processing', 'error', 'deleted']
  assert.deepEqual(states.filter(state => isPreparing({ state })), ['receiving', 'processing'])
})

test('identifiant d’une route : entier positif seulement', () => {
  assert.equal(routeId('12'), 12)
  assert.equal(routeId(['7', '8']), 7)
  for (const bad of [undefined, '', '0', 'abc', '12a', '-3', '1.5', ' 4']) assert.equal(routeId(bad), null, String(bad))
})

test('numéro d’un épisode', () => {
  assert.equal(episodeNumberLabel({ episode_number: 3, season_number: 2 }), 'S2 · #3')
  assert.equal(episodeNumberLabel({ episode_number: 3, season_number: null }), '#3')
  assert.equal(episodeNumberLabel({ episode_number: null, season_number: 2 }), '')
})

test('plateformes inscrites, dans l’ordre des plateformes', () => {
  const ids = (listings: Record<string, string>) => listedDirectories({ listings }).map(d => d.id)
  assert.deepEqual(ids({ deezer: 'https://www.deezer.com/fr/show/1', spotify: 'https://open.spotify.com/show/a' }), ['spotify', 'deezer'])
  assert.deepEqual(ids({ apple: '' }), [])
  assert.deepEqual(ids({}), [])
})
