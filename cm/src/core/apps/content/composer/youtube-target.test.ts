// FICHIER COPIÉ depuis shared/cm-core/apps/content/composer/youtube-target.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import {
  YT_CAPTION_STATE_TEXT, YT_FIRST_COMMENT_STATE_TEXT, YT_NOTIFY_FROZEN_HINT, YT_PLAYLIST_STATE_TEXT, YT_UPLOAD_STEP_TEXT, YT_UPLOAD_STEPS,
  defaults, fromApi, toApi, youtubeProblems, type YouTubeConfig, type YouTubeOpts,
} from '../../../socle/youtube.ts'
import {
  UNPUBLISH_PATCH, frozenOpts, studioFieldsShown, timeProblem, withRelease, withoutFrozen, youtubeEditProblems, youtubeEditStart as editStart,
  youtubeTargetPatch as targetPatch, youtubeTargetView, type YouTubeEditState, type YouTubeTargetCtx, type YouTubeTargetInput,
} from './youtube-target.ts'

const youtubeEditStart = (item: YouTubeTargetInput) => editStart(item, o => fromApi(o, defaults()))
const youtubeTargetPatch = (start: YouTubeOpts, next: YouTubeOpts, s: YouTubeEditState) => targetPatch(start, next, s, toApi)

const AT = '2026-12-20T20:30:00Z'
const config: YouTubeConfig = { youtube_max_duration_sec: 180, youtube_long_max_duration_sec: 43200,
  features: { youtube_long: true, youtube_edit: true, youtube_captions: true, youtube_playlists: true } }
const target = (status: string, options: Record<string, unknown> = {}, external_id: string | null = null): YouTubeTargetInput =>
  ({ status, scheduled_at: AT, external_id, options: { title: 'Conte', made_for_kids: false, privacy_status: 'public', ...options } })
const ctx = (p: Partial<YouTubeTargetCtx> = {}): YouTubeTargetCtx =>
  ({ targets: [{ status: 'SCHEDULED' }], duration: 600, config, canEdit: true, video: true, ...p })

test('étapes : envoi, traitement, prête avec sa date de sortie, publiée', () => {
  const sent = (state: string) => target('SCHEDULED', { youtube_upload: { state, video_id: 'abc', publish_at: '2026-12-20T20:30:00+00:00' } })
  assert.equal(youtubeTargetView(sent('uploading'), ctx()).step, 'upload')
  assert.equal(youtubeTargetView(sent('sent'), ctx()).step, 'processing')
  const ready = youtubeTargetView(sent('processed'), ctx())
  assert.equal(ready.step, 'ready')
  assert.equal(ready.releaseAt, '2026-12-20T20:30:00+00:00')
  assert.equal(ready.uploaded, true)
  assert.equal(ready.studio, 'https://studio.youtube.com/video/abc/edit')
  assert.equal(youtubeTargetView(target('PUBLISHED', {}, 'xyz'), ctx()).step, 'published')
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx()).step, null)
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx()).releaseAt, AT)
})

test('YouTube Studio : lien donné par le serveur, sinon celui de la vidéo publiée, sinon aucun', () => {
  assert.equal(youtubeTargetView(target('PUBLISHED', { youtube_upload: { studio_url: 'https://studio.youtube.com/x' } }, 'xyz'), ctx()).studio, 'https://studio.youtube.com/x')
  assert.equal(youtubeTargetView(target('PUBLISHED', {}, 'xyz'), ctx()).studio, 'https://studio.youtube.com/video/xyz/edit')
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx()).studio, null)
})

test('avant la sortie : modifier, miniature d’une vidéo longue, remplacer tant qu’aucune cible n’est partie ; pas de dépublier', () => {
  const a = youtubeTargetView(target('SCHEDULED'), ctx()).actions
  assert.deepEqual(a, { edit: true, unpublish: false, thumbnail: true, replaceVideo: true, removeCaptions: true })
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx({ targets: [{ status: 'SCHEDULED' }, { status: 'PUBLISHED' }] })).actions.replaceVideo, false)
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx({ duration: 60 })).actions.thumbnail, false)
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx({ video: false })).actions.replaceVideo, false)
})

test('miniature selon le format : vidéo choisie à 3 min ou moins, jamais pour un Short choisi', () => {
  assert.equal(youtubeTargetView(target('SCHEDULED', { format: 'long' }), ctx({ duration: 60 })).actions.thumbnail, true)
  assert.equal(youtubeTargetView(target('SCHEDULED', { format: 'short' }), ctx({ duration: 60 })).actions.thumbnail, false)
  assert.equal(youtubeTargetView(target('SCHEDULED', { format: null }), ctx({ duration: 600 })).actions.thumbnail, true)
  assert.equal(youtubeTargetView(target('SCHEDULED', { format: 'long' }), ctx({ duration: 60, video: false })).actions.thumbnail, false)
})

test('après la sortie : modifier et dépublier, miniature, plus de remplacement', () => {
  const a = youtubeTargetView(target('PUBLISHED', {}, 'xyz'), ctx({ targets: [{ status: 'PUBLISHED' }] })).actions
  assert.deepEqual(a, { edit: true, unpublish: true, thumbnail: true, replaceVideo: false, removeCaptions: true })
  assert.equal(youtubeTargetView(target('PUBLISHED', { privacy_status: 'private' }, 'xyz'), ctx()).actions.unpublish, false)
})

test('serveur sans modification YouTube ou lecture seule : aucune action d’écriture', () => {
  const old = youtubeTargetView(target('PUBLISHED', {}, 'xyz'), ctx({ config: { ...config, features: { youtube_long: true } } })).actions
  assert.deepEqual(old, { edit: false, unpublish: false, thumbnail: false, replaceVideo: false, removeCaptions: false })
  const reader = youtubeTargetView(target('SCHEDULED'), ctx({ canEdit: false })).actions
  assert.deepEqual(reader, { edit: false, unpublish: false, thumbnail: false, replaceVideo: false, removeCaptions: false })
  assert.equal(youtubeTargetView(target('FAILED'), ctx()).actions.edit, false)
})

test('sous-titres listés depuis youtube_upload avec leur état, entrées sans langue écartées', () => {
  const v = youtubeTargetView(target('PUBLISHED', { youtube_upload: { captions: [{ language: 'fr', name: 'Français', state: 'sent' }, { language: '' }] } }, 'xyz'), ctx())
  assert.deepEqual(v.captions, [{ language: 'fr', name: 'Français', status: { label: 'Envoyés à YouTube', tone: 'ok', detail: null } }])
})

test('playlists et premier commentaire : refus de YouTube et chaîne à reconnecter visibles', () => {
  const reconnect = 'YouTube : reconnectez la chaîne pour ajouter la vidéo à une playlist ou poster un commentaire.'
  const v = youtubeTargetView(target('PUBLISHED', { youtube_upload: {
    captions: [{ language: 'en', state: 'failed', error: 'YouTube : fichier refusé.' }],
    playlists: [{ id: 'PL1', title: 'Contes', state: 'failed', error: 'YouTube : playlist introuvable.' }, { title: 'Soirée', state: 'pending', error: reconnect }],
    first_comment: { state: 'refused', notice: 'YouTube : commentaires désactivés sur la vidéo, le premier commentaire n\'a pas été posté.' },
  } }, 'xyz'), ctx())
  assert.deepEqual(v.captions[0].status, { label: 'Refusés par YouTube', tone: 'danger', detail: 'YouTube : fichier refusé.' })
  assert.deepEqual(v.playlists.map(p => [p.name, p.status.label, p.status.tone, p.status.detail]), [
    ['Contes', 'Refusée par YouTube', 'danger', 'YouTube : playlist introuvable.'], ['Soirée', 'Ajout en attente', 'warn', reconnect],
  ])
  assert.equal(v.firstComment?.label, 'Premier commentaire non posté')
  assert.equal(v.firstComment?.tone, 'danger')
  const none = youtubeTargetView(target('SCHEDULED'), ctx())
  assert.deepEqual([none.playlists, none.firstComment], [[], null])
})

test('envoi en cours : vidéo considérée comme reçue, « Prévenir les abonnés » figé', () => {
  for (const state of ['uploading', 'sent', 'processed']) {
    assert.equal(youtubeTargetView(target('SCHEDULED', { youtube_upload: { state } }), ctx()).uploaded, true, state)
  }
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx()).uploaded, false)
  const view = youtubeTargetView(target('SCHEDULED', { youtube_upload: { state: 'uploading' } }), ctx())
  const start = youtubeEditStart(target('SCHEDULED', { youtube_upload: { state: 'uploading' } }))
  const from = new Date(AT)
  assert.equal(youtubeTargetPatch(start, { ...start, notify: !start.notify }, { released: view.released, uploaded: view.uploaded, from, when: from }), null)
})

test('saisie de départ : publique envoyée à l’avance = planifiée à l’heure de la cible ; après la sortie, jamais planifiée', () => {
  const ahead = youtubeEditStart(target('SCHEDULED', { youtube_upload: { state: 'processed', publish_at: '2026-12-20T20:30:00+00:00' } }))
  assert.equal(ahead.visibility, 'scheduled')
  assert.equal(ahead.publishAt, new Date(AT).toISOString())
  assert.equal(youtubeEditStart(target('SCHEDULED')).visibility, 'public')
  assert.equal(youtubeEditStart(target('SCHEDULED', { privacy_status: 'unlisted' })).visibility, 'unlisted')
  const out = youtubeEditStart(target('PUBLISHED', { publish_at: AT }))
  assert.equal(out.visibility, 'public')
  assert.equal(out.publishAt, '')
})

test('PATCH : rien de changé → null ; seulement les champs changés', () => {
  const from = new Date(AT)
  const start = youtubeEditStart(target('SCHEDULED'))
  const s = { released: false, uploaded: false, from, when: from }
  assert.equal(youtubeTargetPatch(start, start, s), null)
  assert.deepEqual(youtubeTargetPatch(start, { ...start, title: 'Nouveau titre', tags: 'conte, grimm' }, s),
    { options: { title: 'Nouveau titre', tags: ['conte', 'grimm'] } })
  const later = new Date('2026-12-21T20:30:00Z')
  assert.deepEqual(youtubeTargetPatch(start, start, { ...s, when: later }), { scheduled_at: later.toISOString() })
})

test('PATCH avant la sortie : planifiée → date de sortie = nouvelle heure ; non répertoriée retire la date', () => {
  const from = new Date(AT), later = new Date('2026-12-21T20:30:00Z')
  const start = youtubeEditStart(target('SCHEDULED', { youtube_upload: { state: 'processed', publish_at: AT } }))
  assert.deepEqual(youtubeTargetPatch(start, start, { released: false, uploaded: true, from, when: later }),
    { scheduled_at: later.toISOString(), options: { publish_at: later.toISOString() } })
  assert.deepEqual(youtubeTargetPatch(start, { ...start, visibility: 'unlisted' }, { released: false, uploaded: true, from, when: from }),
    { options: { privacy_status: 'unlisted', publish_at: null } })
})

test('PATCH après la sortie : heure, date de sortie, « Prévenir les abonnés » et premier commentaire jamais envoyés', () => {
  const from = new Date(AT)
  const start = youtubeEditStart(target('PUBLISHED', {}, 'xyz'))
  const next = { ...start, visibility: 'private' as const, notify: !start.notify, firstComment: 'Merci !', license: 'creativeCommon' as const }
  assert.deepEqual(youtubeTargetPatch(start, next, { released: true, uploaded: true, from, when: new Date('2026-12-22T10:00:00Z') }),
    { options: { privacy_status: 'private', license: 'creativeCommon' } })
})

test('PATCH avant la sortie, vidéo déjà envoyée : « Prévenir les abonnés » figé, premier commentaire envoyé', () => {
  const from = new Date(AT)
  const start = youtubeEditStart(target('SCHEDULED', { youtube_upload: { state: 'sent', video_id: 'abc' } }))
  assert.deepEqual(youtubeTargetPatch(start, { ...start, notify: !start.notify, firstComment: 'Merci !' }, { released: false, uploaded: true, from, when: from }),
    { options: { first_comment: 'Merci !' } })
})

test('réglages de Studio : playlists modifiables après la sortie, premier commentaire seulement avant', () => {
  assert.deepEqual(studioFieldsShown(config, false), { playlists: true, firstComment: true })
  assert.deepEqual(studioFieldsShown(config, true), { playlists: true, firstComment: false })
  assert.deepEqual(studioFieldsShown({ ...config, features: { youtube_edit: true } }, false), { playlists: false, firstComment: false })
  assert.deepEqual(studioFieldsShown(null, false), { playlists: false, firstComment: false })
})

test('PATCH après la sortie : playlists envoyées', () => {
  const from = new Date(AT)
  const start = youtubeEditStart(target('PUBLISHED', { playlists: [{ title: 'Contes' }] }, 'xyz'))
  assert.deepEqual(youtubeTargetPatch(start, { ...start, playlists: [{ title: 'Contes' }, { id: 'PLabcdefghijklmnop' }] }, { released: true, uploaded: true, from, when: from }),
    { options: { playlists: [{ title: 'Contes' }, { id: 'PLabcdefghijklmnop' }] } })
})

test('dépublier = visibilité privée', () => {
  assert.deepEqual(UNPUBLISH_PATCH, { options: { privacy_status: 'private' } })
})

test('contrôles : public enfant à indiquer, date de sortie prise sur l’heure, heure passée refusée', () => {
  const start = youtubeEditStart(target('SCHEDULED', { made_for_kids: null }))
  assert.deepEqual(youtubeEditProblems(start, new Date(AT), config, youtubeProblems), ['indiquez si la vidéo est conçue pour les enfants.'])
  const planned = { ...start, kids: 'no' as const, visibility: 'scheduled' as const, publishAt: '' }
  assert.deepEqual(youtubeEditProblems(planned, new Date(AT), config, youtubeProblems), [])
  assert.equal(withRelease(planned, new Date(AT)).publishAt, new Date(AT).toISOString())
  const from = new Date(AT), now = from.getTime()
  assert.equal(timeProblem(from, from, now + 3_600_000), null)
  assert.equal(timeProblem(from, new Date(now - 3_600_000), now), "L'heure choisie est déjà passée.")
  assert.equal(timeProblem(from, new Date(now + 3_600_000), now), null)
})

test('étapes, réglage figé, états, messages et refus de YouTube écrits par l’API traduits en anglais', () => {
  const dir = new URL('../../../../lib/i18n/en/', import.meta.url), keys = new Set<string>()
  for (const f of readdirSync(dir)) {
    for (const m of readFileSync(new URL(f, dir), 'utf8').matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  const states = [YT_CAPTION_STATE_TEXT, YT_PLAYLIST_STATE_TEXT, YT_FIRST_COMMENT_STATE_TEXT].flatMap(o => Object.values(o))
  const messages = ['YouTube : reconnectez la chaîne pour ajouter ou retirer des sous-titres.',
    'YouTube : reconnectez la chaîne pour ajouter la vidéo à une playlist ou poster un commentaire.',
    "Épinglez-le dans YouTube Studio : l'API ne permet pas d'épingler.",
    "YouTube : commentaires désactivés sur la vidéo, le premier commentaire n'a pas été posté.",
    'Fichier de sous-titres introuvable : ajoutez-le de nouveau.',
    'YouTube : reconnectez la chaîne pour que cm reporte vos changements sur la vidéo déjà envoyée.',
    "L'autorisation Google a expiré ou a été révoquée : reconnectez la chaîne.",
    "Le quota quotidien de l'API YouTube est épuisé. Réessayez demain, après 9 h (minuit, heure du Pacifique).",
    'Trop de requêtes vers YouTube. Patientez une minute puis réessayez.', "YouTube a refusé l'envoi pour cette chaîne.",
    "Chapote n'a pas reçu l'autorisation d'envoyer des vidéos : reconnectez la chaîne.",
    'Erreur temporaire chez YouTube. Réessayez plus tard.']
  for (const k of [...YT_UPLOAD_STEPS.map(s => YT_UPLOAD_STEP_TEXT[s]), YT_NOTIFY_FROZEN_HINT, "L'heure choisie est déjà passée.", ...states, ...messages]) assert.ok(keys.has(k), k)
})

test('champs figés : abonnés prévenus dès l’envoi, premier commentaire après la sortie', () => {
  assert.deepEqual(frozenOpts(false, false), [])
  assert.deepEqual(frozenOpts(false, true), ['notify'])
  assert.deepEqual(frozenOpts(true, true), ['notify', 'firstComment'])
  assert.deepEqual(withoutFrozen({ notify: false, title: 'x', firstComment: 'y' }, ['notify', 'firstComment']), { title: 'x' })
})

test('lien YouTube Studio : l’identifiant de la cible ne sert qu’une fois la vidéo sortie', () => {
  assert.equal(youtubeTargetView(target('SCHEDULED', {}, 'xyz'), ctx()).studio, null)
})

test('miniature : jamais quand le serveur n’accepte pas les vidéos longues', () => {
  const off = { youtube_max_duration_sec: 180, features: { ...config.features, youtube_long: false } }
  assert.equal(youtubeTargetView(target('SCHEDULED'), ctx({ config: off })).actions.thumbnail, false)
})
