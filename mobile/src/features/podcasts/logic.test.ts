import { test } from 'node:test'
import assert from 'node:assert/strict'
import { EPISODE_PROBLEM_TEXT, SHOW_PROBLEM_TEXT, type PodcastEpisode, type PodcastShow } from '../../core/podcast.ts'
import {
  ASSET_MISSING, AUDIO_PICKER_TYPES, EMPTY_FILE, FILE_MISSING, IMAGE_HEAVY, IMAGE_MISSING, IMAGE_SIDE, IMAGE_TYPE,
  LISTING_URL_INVALID, REFRESH_IDLE, STALLED_REFRESHES_MAX, UNSUPPORTED_FILE, addCategory, afterCreate, barShares, chooseFile, clientRows,
  conflictOutcome, episodeBody, episodeFormProblem, episodeNumberLabel, episodeStateLabel, episodeStateTone, episodeTypeLabel, imageUploadMime, isPreparing, listedDirectories, listingInput,
  nextRefresh, numberOrNull, partsToSend, pickedName, resumePlan, routeId, sentShare, showBody, showForm, showFormProblem,
  showImageProblem, showImageRequired, slugFrozen, subcategoryLabel, suggestedEpisodeNumber, reselectProblem, uploadFailure,
  UPLOAD_CANCELLED, UPLOAD_CUT, UPLOAD_OTHER_FILE, UPLOAD_OUT_OF_SYNC, UPLOAD_RESELECT, UPLOAD_STOPPED, UPLOAD_UNREADABLE,
  WHEN_PAST, type RefreshWatch,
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
  assert.deepEqual(resumePlan({ audio_state: 'receiving' }), { kind: 'refused', error: EMPTY_FILE })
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

test('numéro proposé pour un nouvel épisode', () => {
  const eps = [{ episode_number: 2 }, { episode_number: null }, { episode_number: 5 }] as PodcastEpisode[]
  assert.equal(suggestedEpisodeNumber({ show_type: 'serial', episodes: eps }), '6')
  assert.equal(suggestedEpisodeNumber({ show_type: 'serial', episodes: [] }), '1')
  assert.equal(suggestedEpisodeNumber({ show_type: 'episodic', episodes: eps }), '')
})

test('refus d’un nouvel épisode avant tout appel', () => {
  const now = new Date(at.getTime() - 3600_000)
  const later = { when: 'later' as const, at }
  assert.equal(episodeFormProblem({ ...fields, title: ' ' }, 'file', true, null, later, now), EPISODE_PROBLEM_TEXT.title)
  assert.equal(episodeFormProblem({ ...fields, season_number: 0 }, 'file', true, null, later, now), EPISODE_PROBLEM_TEXT.number)
  assert.equal(episodeFormProblem({ ...fields, episode_number: Number('abc') }, 'file', true, null, later, now), EPISODE_PROBLEM_TEXT.number)
  assert.equal(episodeFormProblem(fields, 'file', false, 7, later, now), FILE_MISSING)
  assert.equal(episodeFormProblem(fields, 'asset', true, null, later, now), ASSET_MISSING)
  assert.equal(episodeFormProblem(fields, 'file', true, null, later, now), null)
  assert.equal(episodeFormProblem(fields, 'asset', false, 7, later, now), null)
})

test('heure de sortie programmée : dans le futur seulement', () => {
  assert.equal(episodeFormProblem(fields, 'file', true, null, { when: 'later', at }, new Date(at.getTime() - 60_000)), null)
  assert.equal(episodeFormProblem(fields, 'file', true, null, { when: 'later', at }, at), WHEN_PAST)
  assert.equal(episodeFormProblem(fields, 'file', true, null, { when: 'later', at }, new Date(at.getTime() + 60_000)), WHEN_PAST)
  assert.equal(episodeFormProblem(fields, 'file', true, null, { when: 'now', at }, new Date(at.getTime() + 60_000)), null)
  assert.equal(episodeFormProblem(fields, 'file', true, null, { when: 'draft', at }, new Date(at.getTime() + 60_000)), null)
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

test('envoi en échec : reprise pour un arrêt ou une coupure seulement', () => {
  const err = (status: number, message: string, code?: string) => Object.assign(new Error(message), { status, data: code ? { code } : undefined })
  assert.deepEqual(uploadFailure(err(0, 'Envoi annulé.', UPLOAD_CANCELLED)), { kind: 'resume', text: UPLOAD_STOPPED })
  assert.deepEqual(uploadFailure(err(0, 'Connexion impossible')), { kind: 'resume', text: UPLOAD_CUT, vars: { error: 'Connexion impossible' } })
  assert.deepEqual(uploadFailure(err(503, 'Erreur 503')), { kind: 'resume', text: UPLOAD_CUT, vars: { error: 'Erreur 503' } })
  assert.deepEqual(uploadFailure(new TypeError('Network request failed')),
    { kind: 'resume', text: UPLOAD_CUT, vars: { error: 'Network request failed' } })
  assert.deepEqual(uploadFailure(err(409, 'Morceaux reçus dans le désordre', UPLOAD_OUT_OF_SYNC)),
    { kind: 'resume', text: UPLOAD_CUT, vars: { error: 'Morceaux reçus dans le désordre' } })
  assert.deepEqual(uploadFailure(err(0, 'Fichier illisible', UPLOAD_UNREADABLE)), { kind: 'reselect', text: UPLOAD_RESELECT })
  assert.deepEqual(uploadFailure(err(409, 'Cet épisode n’attend plus de fichier.')), { kind: 'finished' })
  assert.deepEqual(uploadFailure(err(400, 'Morceau hors limites.')), { kind: 'failed', message: 'Morceau hors limites.' })
  assert.deepEqual(uploadFailure(err(403, 'Accès refusé')), { kind: 'failed', message: 'Accès refusé' })
})

test('après la création : envoi du fichier, sauf si la feuille a été fermée entre-temps', () => {
  assert.equal(afterCreate(true, false), 'upload')
  assert.equal(afterCreate(true, true), 'reload')
  assert.equal(afterCreate(false, false), 'added')
  assert.equal(afterCreate(false, true), 'added')
})

test('409 d’un envoi : rendu si l’épisode n’attend plus de fichier, reprise sinon ou si la relecture échoue', () => {
  const ready = { audio_state: 'processing' as const }
  assert.deepEqual(conflictOutcome(ready), { kind: 'done', episode: ready })
  assert.deepEqual(conflictOutcome({ audio_state: 'ready' as const }), { kind: 'done', episode: { audio_state: 'ready' } })
  assert.deepEqual(conflictOutcome({ audio_state: 'receiving' as const }), { kind: 'resume' })
  assert.deepEqual(conflictOutcome(null), { kind: 'resume' })
  const failure = uploadFailure({ status: 409, message: 'Morceaux reçus dans le désordre', data: { code: UPLOAD_OUT_OF_SYNC } })
  assert.equal(failure.kind, 'resume')
})

test('fichier choisi à nouveau : même taille que celle déclarée', () => {
  assert.equal(reselectProblem(30 * MB, 30 * MB), null)
  assert.equal(reselectProblem(30 * MB + 1, 30 * MB), UPLOAD_OTHER_FILE)
  assert.equal(reselectProblem(0, 30 * MB), UPLOAD_OTHER_FILE)
})

test('libellé d’une sous-catégorie', () => {
  assert.equal(subcategoryLabel('Books'), 'Livres')
  assert.equal(subcategoryLabel('Books', 'en'), 'Books')
  assert.equal(subcategoryLabel('Stand-Up', 'fr'), 'Stand-Up')
})
