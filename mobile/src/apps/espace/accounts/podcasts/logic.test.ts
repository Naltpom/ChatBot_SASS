import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseAccountKey } from '../../../../core/socle/accounts.ts'
import { EPISODE_PROBLEM_TEXT, SHOW_PROBLEM_TEXT, type PodcastEpisode, type PodcastShow } from '../../../../core/apps/content/composer/podcast.ts'
import {
  AUDIO_PICKER_TYPES, EMPTY_FILE, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE, LISTING_URL_INVALID, REFRESH_IDLE,
  STALLED_REFRESHES_MAX, UNSUPPORTED_SOUND, addCategory, barShares, chooseSound, clientRows, episodeEdit, episodeEditBody,
  episodeNumberLabel, episodePostId, episodeStateLabel, episodeStateTone, episodeTypeLabel, imageUploadMime, isPreparing,
  listedDirectories, listingInput, nextRefresh, numberOrNull, pickedName, routeId, showAccountKey, showBody, showForm,
  showFormProblem, showImageProblem, showImageRequired, showRights, slugFrozen, subcategoryLabel, type RefreshWatch,
} from './logic.ts'

const MB = 1024 * 1024
test('numéros saisis', () => {
  assert.equal(numberOrNull(''), null)
  assert.equal(numberOrNull('  '), null)
  assert.equal(numberOrNull(' 12 '), 12)
  assert.ok(Number.isNaN(numberOrNull('abc')))
})

test('nom d’un fichier sans nom', () => {
  assert.equal(pickedName({ uri: 'file:///x/clip.mp4?token=1' }), 'clip.mp4')
  assert.equal(pickedName({ uri: 'file:///x/' }), 'episode')
  assert.equal(pickedName({ uri: 'file:///x/%E0%A4', name: '' }), '%E0%A4')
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

test('relecture : arrêtée quand un envoi ne progresse plus, reprise s’il repart', () => {
  const up = (received_bytes: number) => ({ part_size: 8 * MB, part_count: 4, received_bytes, size: 30 * MB })
  const receiving = (received: number) => [{ id: 5, state: 'receiving' as const, upload: up(received) }, { id: 6, state: 'published' as const }]
  let w: RefreshWatch = REFRESH_IDLE
  w = nextRefresh(w, receiving(8 * MB))
  assert.equal(w.refresh, true)
  for (let i = 1; i < STALLED_REFRESHES_MAX; i++) {
    w = nextRefresh(w, receiving(8 * MB))
    assert.equal(w.refresh, true, `relecture ${i}`)
  }
  w = nextRefresh(w, receiving(8 * MB))
  assert.equal(w.refresh, false)
  assert.equal(nextRefresh(w, receiving(8 * MB)).refresh, false)
  w = nextRefresh(w, receiving(16 * MB))
  assert.deepEqual([w.refresh, w.stalled], [true, 0])
})

test('relecture : toujours pendant une préparation, jamais sans épisode en cours', () => {
  const stalled: RefreshWatch = { received: '5:-', stalled: STALLED_REFRESHES_MAX, refresh: false }
  const processing = { id: 7, state: 'processing' as const }
  const emptyUpload = { id: 5, state: 'receiving' as const }
  assert.equal(nextRefresh(stalled, [emptyUpload, processing]).refresh, true)
  assert.equal(nextRefresh(stalled, [emptyUpload]).refresh, false)
  assert.equal(nextRefresh(REFRESH_IDLE, [emptyUpload]).refresh, true)
  assert.deepEqual(nextRefresh(stalled, [{ id: 1, state: 'published' }, { id: 2, state: 'error' }]), REFRESH_IDLE)
  assert.deepEqual(nextRefresh(REFRESH_IDLE, []), REFRESH_IDLE)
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

test('état et type d’un épisode : libellé et couleur, repli pour une valeur inconnue de l’API', () => {
  assert.equal(episodeStateLabel('published'), 'Publié')
  assert.equal(episodeStateTone('published'), 'ok')
  assert.equal(episodeStateTone('error'), 'err')
  assert.equal(episodeStateTone('scheduled'), 'info')
  assert.equal(episodeStateLabel('archived'), 'archived')
  assert.equal(episodeStateTone('archived'), 'muted')
  assert.equal(episodeStateLabel('constructor'), 'constructor')
  assert.equal(episodeStateTone('toString'), 'muted')
  assert.equal(episodeTypeLabel('trailer'), 'Bande-annonce')
  assert.equal(episodeTypeLabel('teaser'), 'teaser')
})

test('type de l’image envoyée', () => {
  assert.equal(imageUploadMime({ uri: 'file:///a.jpg', mimeType: 'image/png' }), 'image/png')
  assert.equal(imageUploadMime({ uri: 'file:///a.png' }), 'image/png')
  assert.equal(imageUploadMime({ uri: 'file:///a.png', mimeType: 'image/jpeg' }), 'image/jpeg')
  assert.equal(imageUploadMime({ uri: 'file:///a', mimeType: null }), 'image/jpeg')
})

const SHOW = {
  id: 4, slug: 'mon-podcast', title: 'Mon podcast', subtitle: null, description: 'D', author: 'A', owner_name: null,
  owner_email: 'podcast@exemple.fr', language: 'en', categories: [['Arts', null]], explicit: true, show_type: 'serial',
  website: null, copyright: null, locked: false, published: 0,
} as unknown as PodcastShow

test('formulaire d’une émission nouvelle ou existante', () => {
  const blank = showForm(null)
  assert.equal(blank.language, 'fr')
  assert.equal(blank.locked, true)
  assert.equal(blank.show_type, 'episodic')
  assert.deepEqual(blank.categories, [])
  const f = showForm(SHOW)
  assert.equal(f.subtitle, '')
  assert.equal(f.locked, false)
  assert.equal(f.slug, 'mon-podcast')
  assert.equal(showFormProblem(f), null)
  assert.equal(showFormProblem({ ...f, categories: [] }), SHOW_PROBLEM_TEXT.categories_empty)
  assert.equal(showFormProblem({ ...f, owner_email: 'moi' }), SHOW_PROBLEM_TEXT.owner_email)
  assert.equal(showFormProblem({ ...f, slug: 'A' }), SHOW_PROBLEM_TEXT.slug)
})

test('adresse du flux envoyée seulement si elle change et n’est pas figée', () => {
  const f = showForm(SHOW)
  assert.equal(slugFrozen(null), false)
  assert.equal(slugFrozen(SHOW), false)
  assert.equal(slugFrozen({ published: 1 }), true)
  assert.equal(showBody({ ...f, slug: 'nouvelle' }, null).slug, 'nouvelle')
  assert.equal(showBody({ ...f, slug: 'nouvelle' }, SHOW).slug, 'nouvelle')
  assert.equal('slug' in showBody(f, SHOW), false)
  assert.equal('slug' in showBody({ ...f, slug: 'nouvelle' }, { ...SHOW, published: 2 }), false)
  assert.equal(showBody(f, SHOW).title, 'Mon podcast')
})

test('catégories : 3 au plus, sans doublon', () => {
  const one = addCategory([], ['Arts', 'Books'])
  assert.deepEqual(one, [['Arts', 'Books']])
  assert.equal(addCategory(one, ['Arts', 'Books']), one)
  const two = addCategory(one, ['Arts', null])
  assert.equal(two.length, 2)
  const three = addCategory(two, ['History', null])
  assert.equal(addCategory(three, ['Technology', null]), three)
})

test('adresse de l’émission sur une plateforme : https seulement, vide = effacer', () => {
  assert.deepEqual(listingInput('  https://open.spotify.com/show/abc  '), { url: 'https://open.spotify.com/show/abc' })
  assert.deepEqual(listingInput('   '), { url: null })
  assert.deepEqual(listingInput('http://open.spotify.com/show/abc'), { error: LISTING_URL_INVALID })
  assert.deepEqual(listingInput('open.spotify.com/show/abc'), { error: LISTING_URL_INVALID })
  assert.deepEqual(listingInput(`https://x.fr/${'a'.repeat(500)}`), { error: LISTING_URL_INVALID })
})

test('écoutes : hauteur des barres et applis', () => {
  assert.deepEqual(barShares([{ downloads: 0 }, { downloads: 5 }, { downloads: 10 }]), [0, 0.5, 1])
  assert.deepEqual(barShares([{ downloads: 0 }, { downloads: 0 }]), [0, 0])
  assert.deepEqual(barShares([]), [])
  assert.deepEqual(clientRows({ spotify: 3, apple: 9, inconnue: 2, other: 1, browser: 4 }), [
    { key: 'apple', label: 'Apple Podcasts', n: 9 },
    { key: 'browser', label: 'Navigateur', n: 4 },
    { key: 'spotify', label: 'Spotify', n: 3 },
    { key: 'other', label: 'Autres applis', n: 3 },
  ])
  assert.deepEqual(clientRows({}), [])
  assert.deepEqual(clientRows({ constructor: 2 }), [{ key: 'other', label: 'Autres applis', n: 2 }])
})

test('image obligatoire à la création seulement, y compris une création dont l’image a échoué', () => {
  const show = { image_url: null } as PodcastShow
  assert.equal(showImageRequired(null, null), true)
  assert.equal(showImageRequired(null, { image_url: null }), true)
  assert.equal(showImageRequired(null, { image_url: 'https://cm/x.jpg' }), false)
  assert.equal(showImageRequired(show, null), false)
  assert.equal(showImageRequired({ ...show, image_url: 'https://cm/x.jpg' }, null), false)
})

test('libellé d’une sous-catégorie', () => {
  assert.equal(subcategoryLabel('Books'), 'Livres')
  assert.equal(subcategoryLabel('Books', 'en'), 'Books')
  assert.equal(subcategoryLabel('Stand-Up', 'fr'), 'Stand-Up')
})

test('sons acceptés : MP3 et M4A seulement, type du téléphone sans extension', () => {
  assert.deepEqual(chooseSound({ uri: 'content://x/1', name: 'ep.mp3', size: 30 * MB, type: 'audio/mpeg' }), { name: 'ep.mp3', size: 30 * MB })
  assert.deepEqual(chooseSound({ uri: 'file:///a/ep.M4A', name: 'ep.M4A', size: 5 }), { name: 'ep.M4A', size: 5 })
  for (const name of ['v.mp4', 'v.mov', 'notes.txt', 'doc.pdf', 'son.wav']) {
    assert.deepEqual(chooseSound({ uri: `file:///a/${name}`, name, size: 5, type: 'audio/mpeg' }), { error: UNSUPPORTED_SOUND }, name)
  }
  assert.deepEqual(chooseSound({ uri: 'file:///a/x.mp3', name: 'x.mp3', size: 0 }), { error: EMPTY_FILE })
  for (const type of AUDIO_PICKER_TYPES) {
    assert.deepEqual(chooseSound({ uri: 'content://media/audio/42', name: 'enregistrement', size: 5, type }), { name: 'enregistrement', size: 5 }, type)
  }
  assert.deepEqual(chooseSound({ uri: 'content://media/42', name: 'clip', size: 5, type: 'video/mp4' }), { error: UNSUPPORTED_SOUND })
  assert.ok(AUDIO_PICKER_TYPES.every(t => t.startsWith('audio/')))
})

test('fiche du compte d’une émission : clé podcast:<id>', () => {
  assert.equal(showAccountKey(12), 'podcast:12')
  assert.deepEqual(parseAccountKey(showAccountKey(12)), { platform: 'podcast', id: 12 })
})

test('droits : réglages au propriétaire, épisodes à qui peut publier', () => {
  assert.deepEqual(showRights(true, { can_edit: true }), { settings: true, episodes: true })
  assert.deepEqual(showRights(false, { can_edit: true }), { settings: false, episodes: true })
  assert.deepEqual(showRights(false, { can_edit: false }), { settings: false, episodes: false })
  assert.deepEqual(showRights(true, null), { settings: true, episodes: false })
  // can_manage de l'émission l'emporte : éditeur partagé (« Peut publier »), réglages fermés, épisodes ouverts.
  assert.deepEqual(showRights(true, { can_edit: true, can_manage: false }), { settings: false, episodes: true })
  assert.deepEqual(showRights(false, { can_edit: true, can_manage: true }), { settings: true, episodes: true })
})

test('modification d’un épisode : champs repris, corps envoyé, refus avant tout appel', () => {
  const ep = { title: 'Le conte', description: 'Il était une fois', episode_number: 3, season_number: null, episode_type: 'bonus' as const }
  const d = episodeEdit(ep)
  assert.deepEqual(d, { title: 'Le conte', description: 'Il était une fois', number: '3', season: '', type: 'bonus' })
  assert.deepEqual(episodeEditBody({ ...d, title: ' Le conte ' }),
    { body: { title: 'Le conte', description: 'Il était une fois', episode_number: 3, season_number: null, episode_type: 'bonus' } })
  assert.deepEqual(episodeEditBody({ ...d, title: ' ' }), { error: EPISODE_PROBLEM_TEXT.title })
  assert.deepEqual(episodeEditBody({ ...d, season: '0' }), { error: EPISODE_PROBLEM_TEXT.number })
  assert.deepEqual(episodeEditBody({ ...d, number: 'abc' }), { error: EPISODE_PROBLEM_TEXT.number })
})

test('publication d’où vient un épisode', () => {
  assert.equal(episodePostId({ source: { kind: 'post', id: 42 } }), 42)
  assert.equal(episodePostId({ source: { kind: 'upload', file_name: 'a.mp3' } }), null)
  assert.equal(episodePostId({ source: null }), null)
})
