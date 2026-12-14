import { test } from 'node:test'
import assert from 'node:assert/strict'
import { podcastDefaults, podcastFromApi, podcastProblems, podcastRecap, podcastToApi, type PodcastOpts } from './podcast-options.ts'

const opts = (o: Partial<PodcastOpts> = {}): PodcastOpts => ({ ...podcastDefaults(), ...o })
const fr = (k: string) => k
const post = { title: 'Le Roi Grenouille', caption: 'Un conte de Grimm' }

test('toApi : seulement ce qui est rempli ; explicit vide = réglage de l’émission', () => {
  assert.deepEqual(podcastToApi(opts()), { episode_type: 'full' })
  assert.deepEqual(podcastToApi(opts({ title: '  Épisode 1  ', description: 'Texte', episode: ' 3 ', season: '2', type: 'bonus', explicit: 'no' })),
    { title: 'Épisode 1', description: 'Texte', episode_number: 3, season_number: 2, episode_type: 'bonus', explicit: false })
  assert.equal(podcastToApi(opts({ explicit: 'yes' })).explicit, true)
  assert.ok(!('explicit' in podcastToApi(opts({ explicit: '' }))))
  assert.ok(!('description' in podcastToApi(opts({ description: '   ' }))))
})

test('fromApi : options de l’API reprises, valeurs absentes ou invalides gardées', () => {
  const b = opts({ title: 'Base', type: 'trailer', explicit: 'yes' })
  assert.deepEqual(podcastFromApi({ title: 'T', description: 'D', episode_number: 4, season_number: 1, episode_type: 'bonus', explicit: false }, b),
    { title: 'T', description: 'D', episode: '4', season: '1', type: 'bonus', explicit: 'no' })
  assert.deepEqual(podcastFromApi({ title: 7, episode_number: '4', episode_type: 'inconnu', explicit: 'oui' }, b), b)
  assert.equal(podcastFromApi({ explicit: true }, opts()).explicit, 'yes')
})

test('problems : repli sur le titre et la légende de la publication, numéros invalides', () => {
  assert.deepEqual(podcastProblems(opts(), post), [])
  // Sans légende : la description reprend le titre.
  assert.deepEqual(podcastProblems(opts(), { title: 'Titre', caption: '' }), [])
  assert.deepEqual(podcastProblems(opts(), { title: '', caption: '' }), ['Le titre est obligatoire.', 'La description est obligatoire.'])
  const number = 'Numéros d’épisode et de saison : nombres entiers de 1 à 100 000.'
  for (const bad of ['0', '-1', '2.5', 'abc', '100001']) assert.deepEqual(podcastProblems(opts({ episode: bad }), post), [number], bad)
  assert.deepEqual(podcastProblems(opts({ season: 'x' }), post), [number])
  assert.deepEqual(podcastProblems(opts({ episode: ' ', season: '' }), post), [])
  assert.deepEqual(podcastProblems(opts({ title: 'x'.repeat(256) }), post), ['Titre : 255 caractères au plus.'])
})

test('recap : repli titre et légende, numéros seulement remplis, explicit vide = comme l’émission', () => {
  assert.deepEqual(podcastRecap(opts(), post, fr), [
    ['Titre', 'Le Roi Grenouille'], ['Description', 'Un conte de Grimm'],
    ['Type d’épisode', 'Épisode complet'], ['Contenu explicite', 'Comme l’émission'],
  ])
  assert.deepEqual(podcastRecap(opts(), { title: 'Seul titre', caption: '' }, fr)[1], ['Description', 'Seul titre'])
  assert.deepEqual(podcastRecap(opts(), { title: ' ', caption: '' }, fr).slice(0, 2), [['Titre', '—'], ['Description', '—']])
  assert.deepEqual(podcastRecap(opts({ title: 'Mien', description: 'Ma description', episode: '3', season: '1', type: 'trailer', explicit: 'yes' }), post, fr), [
    ['Titre', 'Mien'], ['Description', 'Ma description'], ['N° d’épisode', '3'], ['Saison', '1'],
    ['Type d’épisode', 'Bande-annonce'], ['Contenu explicite', 'oui'],
  ])
  assert.equal(podcastRecap(opts({ explicit: 'no' }), post, fr)[3][1], 'non')
})
