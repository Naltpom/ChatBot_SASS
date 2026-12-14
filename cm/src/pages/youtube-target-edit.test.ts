import { test } from 'node:test'
import assert from 'node:assert/strict'
import { youtubeEditProblems, youtubeEditStart, youtubeTargetPatch, type YouTubeTargetInput } from '../core/apps/content/composer/youtube-target.ts'
import { problemsOf, youtubeDefaults, youtubeFromApi, youtubeToApi, type YouTubeOpts } from '../composer/youtube-options.ts'

const target = (patch: Partial<YouTubeTargetInput> = {}): YouTubeTargetInput => ({
  status: 'SCHEDULED', scheduled_at: '2027-03-01T20:30:00Z', external_id: null,
  options: { title: 'Le roi grenouille', privacy_status: 'public', made_for_kids: false, tags: ['conte'] }, ...patch,
})
const start = (item: YouTubeTargetInput) => youtubeEditStart(item, o => youtubeFromApi(o, youtubeDefaults(null)))
const WHEN = new Date('2027-03-01T21:30'), LATER = new Date('2027-03-02T21:30')
const patch = (initial: YouTubeOpts, edited: YouTubeOpts, when: Date | null, released = false, uploaded = false) =>
  youtubeTargetPatch(initial, edited, { released, uploaded, from: WHEN, when }, youtubeToApi)

test('saisie du site : une vidéo sortie n’est plus planifiée', () => {
  const options = { publish_at: '2027-03-01T20:30:00Z', privacy_status: 'public' }
  assert.equal(start(target({ options })).visibility, 'scheduled')
  assert.equal(start(target({ status: 'PUBLISHED', options })).visibility, 'public')
})

test('PATCH du site : seulement les champs changés, mots-clés et playlists saisis en texte', () => {
  const initial = start(target())
  assert.equal(patch(initial, initial, WHEN), null)
  assert.deepEqual(patch(initial, { ...initial, title: 'Nouveau', tags: 'conte, grimm' }, WHEN), { options: { title: 'Nouveau', tags: ['conte', 'grimm'] } })
  assert.deepEqual(patch(initial, { ...initial, title: '' }, WHEN), { options: { title: null } })
  assert.deepEqual(patch(initial, initial, LATER), { scheduled_at: LATER.toISOString() })
})

test('PATCH du site : « planifiée » sort à l’heure de la cible', () => {
  const initial = start(target())
  assert.deepEqual(patch(initial, { ...initial, visibility: 'scheduled' }, WHEN, false, true), { options: { publish_at: WHEN.toISOString() } })
})

test('PATCH du site après la sortie : visibilité et textes seulement', () => {
  const initial = start(target({ status: 'PUBLISHED' }))
  const edited = { ...initial, notify: false, firstComment: 'Merci !', visibility: 'unlisted' as const, description: 'Chapitres' }
  assert.deepEqual(patch(initial, edited, new Date('2027-04-01T10:00'), true, true), { options: { privacy_status: 'unlisted', description: 'Chapitres' } })
})

test('saisie du site refusée : mêmes contrôles que le composeur, sans la durée', () => {
  const o = start(target())
  assert.deepEqual(youtubeEditProblems(o, WHEN, { youtube_max_duration_sec: 180 }, problemsOf), [])
  assert.deepEqual(youtubeEditProblems({ ...o, kids: '' }, WHEN, null, problemsOf), ['indiquez si la vidéo est conçue pour les enfants.'])
  assert.deepEqual(youtubeEditProblems({ ...o, visibility: 'scheduled' }, null, null, problemsOf), ['indiquez la date de sortie de la vidéo planifiée.'])
})
