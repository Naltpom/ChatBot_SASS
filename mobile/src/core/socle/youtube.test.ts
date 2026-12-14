// FICHIER COPIÉ depuis shared/cm-core/socle/youtube.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { targetCaptionsPath } from './api-paths.ts'
import {
  canReplaceVideo, captionProblem, captionStatus, chosenFormat, defaults, durationProblem, formatAsked, formatChoices, firstCommentStatus, fromApi, isLongVideo, onlineEditable,
  playlistStatus, studioUrl, tagsLength, toApi, uploadStatuses, uploadStep, visibilityChoices, youtubeProblems, youtubeUpload, YT_PLAYLISTS_MAX,
} from './youtube.ts'
import type { YouTubeConfig, YouTubeOpts } from './youtube.ts'

const LONG: YouTubeConfig = { youtube_max_duration_sec: 180, youtube_long_max_duration_sec: 43200, features: { youtube_long: true } }
const SHORTS_ONLY: YouTubeConfig = { youtube_max_duration_sec: 180 }

const full: YouTubeOpts = {
  title: 'Blanche-Neige, le conte en entier', description: '00:00 Début\n05:12 Le miroir', tags: 'conte, grimm, histoire du soir',
  category: '24', language: 'fr', audioLanguage: 'fr-FR', visibility: 'scheduled', format: 'long', publishAt: '2027-01-04T20:30:00Z',
  license: 'creativeCommon', embeddable: false, publicStats: false, kids: 'no', synthetic: true, recordingDate: '2026-11-30',
  paidPlacement: true, notify: false, playlists: [{ id: 'PL123' }, { title: 'Contes en entier' }], firstComment: 'Quel conte ensuite ?',
}

test('durée : vidéo longue acceptée, 15 min au plus sur une chaîne connue non vérifiée', () => {
  assert.equal(durationProblem(600, LONG, 'allowed'), null)
  assert.equal(durationProblem(600, LONG, null), null)
  assert.ok(durationProblem(1000, LONG, 'eligible'))
  assert.ok(durationProblem(1000, LONG, 'disallowed'))
  assert.equal(durationProblem(1000, LONG, null), null)
  assert.equal(durationProblem(1000, LONG, 'allowed'), null)
  assert.ok(durationProblem(43201, LONG, 'allowed'))
  assert.equal(durationProblem(43200, LONG, 'allowed'), null)
  assert.equal(durationProblem(null, LONG, 'eligible'), null)
})

test('durée : serveur sans vidéo longue, Shorts seulement', () => {
  assert.equal(durationProblem(180, SHORTS_ONLY, null), null)
  assert.equal(durationProblem(181, SHORTS_ONLY, null), 'vidéo trop longue pour un Short (3 min au plus).')
  assert.equal(durationProblem(181, null, null), 'vidéo trop longue pour un Short (3 min au plus).')
  assert.equal(durationProblem(600, { youtube_long_max_duration_sec: 43200 }, null), null)
  assert.equal(isLongVideo(181, LONG), true)
  assert.equal(isLongVideo(180, LONG), false)
  assert.equal(isLongVideo(null, LONG), false)
})

test('format : au choix jusqu’à la limite des Shorts, vidéo au-delà, Short seul sans vidéo longue', () => {
  assert.equal(formatChoices(60, LONG), 'ask')
  assert.equal(formatChoices(180, LONG), 'ask')
  assert.equal(formatChoices(null, LONG), 'ask')
  assert.equal(formatChoices(181, LONG), 'long')
  assert.equal(formatChoices(60, SHORTS_ONLY), 'short')
  assert.equal(formatChoices(600, SHORTS_ONLY), 'short')
  assert.equal(formatChoices(60, null), 'short')
  assert.equal(chosenFormat('auto', 'ask'), 'short')
  assert.equal(chosenFormat('long', 'ask'), 'long')
  assert.equal(chosenFormat('short', 'ask'), 'short')
  assert.equal(chosenFormat('auto', 'long'), 'long')
  assert.equal(chosenFormat('short', 'long'), 'short')
  assert.equal(chosenFormat('long', 'short'), 'short')
  assert.equal(formatAsked('auto', 'ask'), true)
  assert.equal(formatAsked('auto', 'long'), false)
  assert.equal(formatAsked('short', 'long'), true)
  assert.equal(formatAsked('long', 'short'), false)
})

test('format : vidéo longue choisie à 3 min ou moins, Short refusé au-delà', () => {
  assert.equal(isLongVideo(60, LONG, 'long'), true)
  assert.equal(isLongVideo(null, LONG, 'long'), true)
  assert.equal(isLongVideo(600, LONG, 'short'), false)
  assert.equal(isLongVideo(60, LONG, 'auto'), false)
  assert.equal(isLongVideo(600, LONG, 'auto'), true)
  const tooLong = 'un Short dure 3 min au plus : choisissez « Vidéo ».'
  assert.equal(durationProblem(181, LONG, 'allowed', 'short'), tooLong)
  assert.equal(durationProblem(180, LONG, 'allowed', 'short'), null)
  assert.equal(durationProblem(60, LONG, 'allowed', 'long'), null)
  assert.equal(durationProblem(181, SHORTS_ONLY, null, 'short'), 'vidéo trop longue pour un Short (3 min au plus).')
  assert.deepEqual(youtubeProblems({ ...full, format: 'short' }, { duration: 600, config: LONG, longUploads: 'allowed' }), [tooLong])
  assert.deepEqual(youtubeProblems({ ...full, format: 'long' }, { duration: 60, config: LONG, longUploads: 'allowed' }), [])
})

test('format : lu et écrit comme l’API, absent ou null pour l’automatique', () => {
  assert.equal(fromApi({ format: 'short' }).format, 'short')
  assert.equal(fromApi({ format: 'long' }).format, 'long')
  assert.equal(fromApi({ format: null }, { ...defaults(), format: 'long' }).format, 'auto')
  assert.equal(fromApi({}, { ...defaults(), format: 'long' }).format, 'long')
  assert.equal(fromApi({ format: 'vertical' }).format, 'auto')
  assert.equal(toApi({ ...defaults(), format: 'short' }).format, 'short')
  assert.equal('format' in toApi(defaults()), false)
})

test('aller-retour fromApi / toApi de toutes les options', () => {
  const api = toApi(full)
  assert.deepEqual(api, {
    title: 'Blanche-Neige, le conte en entier', description: '00:00 Début\n05:12 Le miroir', tags: ['conte', 'grimm', 'histoire du soir'],
    category_id: '24', default_language: 'fr', default_audio_language: 'fr-FR', privacy_status: 'public',
    publish_at: '2027-01-04T20:30:00Z', format: 'long', license: 'creativeCommon', embeddable: false, public_stats_viewable: false,
    made_for_kids: false, synthetic_media: true, recording_date: '2026-11-30', paid_product_placement: true,
    notify_subscribers: false, playlists: [{ id: 'PL123' }, { title: 'Contes en entier' }], first_comment: 'Quel conte ensuite ?',
  })
  assert.deepEqual(fromApi(api), full)
  for (const visibility of ['public', 'unlisted', 'private'] as const) {
    const o = { ...full, visibility, publishAt: '' }
    assert.deepEqual(fromApi(toApi(o)), o)
  }
  assert.deepEqual(fromApi(toApi(defaults())), defaults())
})

test('toApi : champs vides à null, « planifiée » = publique + date', () => {
  const api = toApi({ ...defaults(), title: '  ', tags: ' #a , ,b ', visibility: 'private', publishAt: '2027-01-01T00:00:00Z' })
  assert.equal(api.title, null)
  assert.equal(api.description, null)
  assert.deepEqual(api.tags, ['a', 'b'])
  assert.equal(api.privacy_status, 'private')
  assert.equal(api.publish_at, null)
  assert.equal(api.default_language, null)
  assert.equal(api.recording_date, null)
  assert.equal(api.first_comment, null)
  assert.equal(api.made_for_kids, null)
  assert.equal('format' in api, false)
  assert.deepEqual(api.playlists, [])
})

test('fromApi : valeurs inconnues ignorées, replis de la base', () => {
  const b = defaults()
  const o = fromApi({ privacy_status: 'secret', license: 'gpl', category_id: 27, recording_date: '2026-11-30T00:00:00Z',
    playlists: [{ id: ' PL9 ' }, { title: '' }, null, { title: 'X' }], made_for_kids: true }, b)
  assert.equal(o.visibility, 'public')
  assert.equal(o.license, 'youtube')
  assert.equal(o.category, '27')
  assert.equal(o.recordingDate, '2026-11-30')
  assert.deepEqual(o.playlists, [{ id: 'PL9' }, { title: 'X' }])
  assert.equal(o.kids, 'yes')
  assert.equal(fromApi({ privacy_status: 'public', publish_at: '2027-01-04T20:30:00Z' }).visibility, 'scheduled')
})

test('problèmes de saisie : mêmes contrôles que l’API', () => {
  assert.deepEqual(youtubeProblems(full, { duration: 600, config: LONG, longUploads: 'allowed' }), [])
  assert.deepEqual(youtubeProblems({ ...full, kids: '' }, { duration: null, config: LONG }), ['indiquez si la vidéo est conçue pour les enfants.'])
  const bad = youtubeProblems({ ...full, title: 'a <b>', language: 'français', publishAt: '',
    playlists: Array.from({ length: YT_PLAYLISTS_MAX + 1 }, (_, i) => ({ id: `PL${i}` })) }, { duration: 1000, config: LONG, longUploads: 'eligible' })
  assert.equal(bad.length, 5)
  assert.ok(youtubeProblems({ ...full, description: 'é'.repeat(2501) }, { duration: null, config: LONG }).length === 1)
  assert.equal(tagsLength(['a b', 'c']), 7)
})

test('visibilités : « planifiée » impossible après la sortie', () => {
  assert.ok(visibilityChoices(false).some(([k]) => k === 'scheduled'))
  assert.ok(!visibilityChoices(true).some(([k]) => k === 'scheduled'))
  assert.equal(visibilityChoices(true).length, 3)
})

test('étapes d’avancement d’une vidéo envoyée à l’avance', () => {
  assert.equal(uploadStep(null, 'SCHEDULED'), null)
  assert.equal(uploadStep({ state: 'uploading' }, 'SCHEDULED'), 'upload')
  assert.equal(uploadStep(null, 'DISPATCHING'), 'upload')
  assert.equal(uploadStep({ state: 'sent', video_id: 'abc' }, 'SCHEDULED'), 'processing')
  assert.equal(uploadStep({ state: 'processed', video_id: 'abc', publish_at: '2027-01-04T20:30:00Z' }, 'SCHEDULED'), 'ready')
  assert.equal(uploadStep({ state: 'processed' }, 'PUBLISHED'), 'published')
  assert.deepEqual(youtubeUpload({ youtube_upload: { state: 'sent' } }), { state: 'sent' })
  assert.equal(youtubeUpload({ youtube_upload: [] }), null)
  assert.equal(youtubeUpload(null), null)
})

test('lien YouTube Studio', () => {
  assert.equal(studioUrl({ video_id: 'abc_1' }), 'https://studio.youtube.com/video/abc_1/edit')
  assert.equal(studioUrl({ video_id: 'abc', studio_url: 'https://studio.youtube.com/video/abc/edit?x=1' }), 'https://studio.youtube.com/video/abc/edit?x=1')
  assert.equal(studioUrl({}), null)
  assert.equal(studioUrl(null), null)
})

test('après la sortie : heure et « Prévenir les abonnés » non modifiables', () => {
  assert.equal(onlineEditable('scheduled_at', true), false)
  assert.equal(onlineEditable('notify_subscribers', true), false)
  assert.equal(onlineEditable('publish_at', true), false)
  assert.equal(onlineEditable('first_comment', true), false)
  assert.equal(onlineEditable('title', true), true)
  assert.equal(onlineEditable('privacy_status', true), true)
  assert.equal(onlineEditable('license', true), true)
  assert.equal(onlineEditable('scheduled_at', false), true)
  assert.equal(onlineEditable('notify_subscribers', false), true)
  assert.equal(onlineEditable('notify_subscribers', false, true), false)
  assert.equal(onlineEditable('scheduled_at', false, true), true)
})

test('format figé dès l’envoi de la vidéo à YouTube', () => {
  assert.equal(onlineEditable('format', false, false), true)
  assert.equal(onlineEditable('format', false, true), false)
  assert.equal(onlineEditable('format', true), false)
})

test('remplacement de la vidéo refusé dès qu’une cible est partie', () => {
  assert.equal(canReplaceVideo([{ status: 'SCHEDULED' }, { status: 'DRAFT' }, { status: 'FAILED' }]), true)
  assert.equal(canReplaceVideo([]), true)
  for (const status of ['PUBLISHED', 'PUBLISHING', 'DISPATCHING', 'ROUTINE_CLAIMED', 'INBOX']) {
    assert.equal(canReplaceVideo([{ status: 'SCHEDULED' }, { status }]), false, status)
  }
})

test('sous-titres : .srt ou .vtt, 2 Mo au plus ; adresse par cible et langue', () => {
  assert.equal(captionProblem({ name: 'conte.FR.srt', size: 1000 }), null)
  assert.equal(captionProblem({ name: 'conte.vtt', size: 2 * 1024 * 1024 }), null)
  assert.ok(captionProblem({ name: 'conte.vtt', size: 2 * 1024 * 1024 + 1 }))
  assert.ok(captionProblem({ name: 'conte.txt', size: 10 }))
  assert.equal(targetCaptionsPath(12), '/api/cm/targets/12/captions')
  assert.equal(targetCaptionsPath(12, 'pt-BR'), '/api/cm/targets/12/captions/pt-BR')
})

test('sous-titres : état lisible de chaque piste, refus et blocage avec leur message', () => {
  assert.deepEqual(captionStatus({ language: 'fr', state: 'sent' }), { label: 'Envoyés à YouTube', tone: 'ok', detail: null })
  assert.deepEqual(captionStatus({ language: 'fr', state: 'pending' }), { label: 'En attente d’envoi à YouTube', tone: 'muted', detail: null })
  const reconnect = 'YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres.'
  assert.deepEqual(captionStatus({ language: 'fr', state: 'pending', error: reconnect }), { label: 'En attente d’envoi à YouTube', tone: 'warn', detail: reconnect })
  assert.deepEqual(captionStatus({ language: 'fr', state: 'failed', error: 'YouTube : fichier refusé.' }),
    { label: 'Refusés par YouTube', tone: 'danger', detail: 'YouTube : fichier refusé.' })
  assert.equal(captionStatus({ language: 'fr', state: 'bizarre' as never }).label, 'En attente d’envoi à YouTube')
})

test('playlists : ajoutée, en attente, refusée', () => {
  assert.deepEqual(playlistStatus({ id: 'PL1', state: 'added' }), { label: 'Vidéo ajoutée', tone: 'ok', detail: null })
  assert.deepEqual(playlistStatus({ title: 'Contes', state: 'failed', error: 'YouTube : playlist introuvable.' }),
    { label: 'Refusée par YouTube', tone: 'danger', detail: 'YouTube : playlist introuvable.' })
  assert.equal(playlistStatus({ title: 'Contes', state: 'pending', error: 'YouTube : reconnectez la chaîne.' }).tone, 'warn')
  assert.equal(playlistStatus({ title: 'Contes' }).tone, 'muted')
})

test('premier commentaire : posté (épinglage à faire), refusé, en attente', () => {
  const pin = 'Épinglez-le dans YouTube Studio : l\'API ne permet pas d\'épingler.'
  assert.deepEqual(firstCommentStatus({ state: 'posted', notice: pin }), { label: 'Premier commentaire posté', tone: 'ok', detail: pin })
  const off = 'YouTube : commentaires désactivés sur la vidéo, le premier commentaire n\'a pas été posté.'
  assert.deepEqual(firstCommentStatus({ state: 'refused', notice: off }), { label: 'Premier commentaire non posté', tone: 'danger', detail: off })
  assert.deepEqual(firstCommentStatus({ state: 'pending' }), { label: 'Posté à la sortie de la vidéo', tone: 'muted', detail: null })
  assert.deepEqual(firstCommentStatus({ state: 'pending', error: 'quota', notice: pin }).detail, 'quota')
})

test('états de l’avancement : pistes, playlists et premier commentaire, entrées illisibles écartées', () => {
  const s = uploadStatuses({
    captions: [{ language: 'fr', name: 'conte.srt', state: 'sent' }, { language: '' }, null as never, { language: 'en', state: 'failed', error: 'x' }],
    playlists: [{ id: 'PL1', title: 'Contes', state: 'added' }, { title: 'Soirée', state: 'pending' }, {}, { id: 'PL2', state: 'failed', error: 'y' }],
    first_comment: { state: 'refused', notice: 'z' },
  })
  assert.deepEqual(s.captions.map(c => [c.language, c.name, c.status.tone]), [['fr', 'conte.srt', 'ok'], ['en', '', 'danger']])
  assert.deepEqual(s.playlists.map(p => [p.key, p.name, p.status.tone]), [['PL1', 'Contes', 'ok'], ['title:Soirée', 'Soirée', 'muted'], ['PL2', 'PL2', 'danger']])
  assert.equal(s.firstComment?.detail, 'z')
  assert.deepEqual(uploadStatuses(null), { captions: [], playlists: [], firstComment: null })
  assert.deepEqual(uploadStatuses({ captions: 'x' as never, first_comment: [] as never }), { captions: [], playlists: [], firstComment: null })
})
