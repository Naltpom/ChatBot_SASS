import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { YT_NOTIFY_FROZEN_HINT, YT_UPLOAD_STEP_TEXT, YT_UPLOAD_STEPS, type YouTubeConfig } from '../../core/youtube.ts'
import {
  UNPUBLISH_PATCH, studioFieldsShown, timeProblem, withRelease, youtubeEditProblems, youtubeEditStart, youtubeTargetPatch, youtubeTargetView,
  type YouTubeTargetCtx, type YouTubeTargetInput,
} from './youtube-target-logic.ts'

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

test('sous-titres listés depuis youtube_upload, entrées sans langue écartées', () => {
  const v = youtubeTargetView(target('PUBLISHED', { youtube_upload: { captions: [{ language: 'fr', name: 'Français' }, { language: '' }] } }, 'xyz'), ctx())
  assert.deepEqual(v.captions, [{ language: 'fr', name: 'Français' }])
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
  assert.deepEqual(youtubeEditProblems(start, new Date(AT), config), ['indiquez si la vidéo est conçue pour les enfants.'])
  const planned = { ...start, kids: 'no' as const, visibility: 'scheduled' as const, publishAt: '' }
  assert.deepEqual(youtubeEditProblems(planned, new Date(AT), config), [])
  assert.equal(withRelease(planned, new Date(AT)).publishAt, new Date(AT).toISOString())
  const from = new Date(AT), now = from.getTime()
  assert.equal(timeProblem(from, from, now + 3_600_000), null)
  assert.equal(timeProblem(from, new Date(now - 3_600_000), now), "L'heure choisie est déjà passée.")
  assert.equal(timeProblem(from, new Date(now + 3_600_000), now), null)
})

test('étapes et réglage figé traduits en anglais', () => {
  const dir = new URL('../../i18n/en/', import.meta.url), keys = new Set<string>()
  for (const f of readdirSync(dir)) {
    for (const m of readFileSync(new URL(f, dir), 'utf8').matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  for (const k of [...YT_UPLOAD_STEPS.map(s => YT_UPLOAD_STEP_TEXT[s]), YT_NOTIFY_FROZEN_HINT, "L'heure choisie est déjà passée."]) assert.ok(keys.has(k), k)
})
