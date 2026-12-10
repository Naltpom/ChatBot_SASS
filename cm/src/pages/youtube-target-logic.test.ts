import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  editProblems, frozenOpts, initialOpts, targetActions, targetPatch, targetState, withoutFrozen, type YouTubeTargetLike,
} from './youtube-target-logic.ts'

const EDIT = { features: { youtube_edit: true, youtube_captions: true } }
const target = (patch: Partial<YouTubeTargetLike> = {}): YouTubeTargetLike => ({
  status: 'SCHEDULED', scheduled_at: '2027-03-01T20:30:00Z', external_id: null,
  options: { title: 'Le roi grenouille', privacy_status: 'public', made_for_kids: false, tags: ['conte'] }, ...patch,
})

test('avancement : étape, vidéo reçue par YouTube, lien de YouTube Studio', () => {
  const none = targetState(target())
  assert.deepEqual([none.step, none.uploaded, none.released, none.studio], [null, false, false, null])
  const ready = targetState(target({ options: { youtube_upload: { state: 'processed', video_id: 'abc', publish_at: '2027-03-01T20:30:00Z' } } }))
  assert.deepEqual([ready.step, ready.uploaded, ready.released], ['ready', true, false])
  assert.equal(ready.studio, 'https://studio.youtube.com/video/abc/edit')
  assert.equal(targetState(target({ options: { youtube_upload: { state: 'uploading' } } })).uploaded, true)
  const out = targetState(target({ status: 'PUBLISHED', external_id: 'xyz', options: {} }))
  assert.deepEqual([out.step, out.uploaded, out.released, out.studio], ['published', true, true, 'https://studio.youtube.com/video/xyz/edit'])
})

test('actions avant la sortie : remplacement tant qu’aucune cible n’est partie, miniature d’une vidéo longue', () => {
  const ctx = { config: EDIT, postTargets: [{ status: 'SCHEDULED' }], long: true }
  assert.deepEqual(targetActions(target(), ctx), { editOnline: false, unpublish: false, replace: true, cover: true, captions: true })
  assert.equal(targetActions(target(), { ...ctx, postTargets: [{ status: 'SCHEDULED' }, { status: 'PUBLISHED' }] }).replace, false)
  assert.equal(targetActions(target(), { ...ctx, postTargets: null }).replace, false)
  assert.equal(targetActions(target(), { ...ctx, long: false }).cover, false)
  assert.equal(targetActions(target(), { ...ctx, config: {} }).captions, false)
  assert.deepEqual(targetActions(target({ status: 'PUBLISHING' }), ctx), { editOnline: false, unpublish: false, replace: false, cover: false, captions: false })
})

test('actions après la sortie : modifier et dépublier si le serveur le permet, plus de remplacement', () => {
  const published = target({ status: 'PUBLISHED' })
  const ctx = { config: EDIT, postTargets: [{ status: 'PUBLISHED' }], long: true }
  assert.deepEqual(targetActions(published, ctx), { editOnline: true, unpublish: true, replace: false, cover: true, captions: true })
  assert.equal(targetActions(target({ status: 'PUBLISHED', options: { privacy_status: 'private' } }), ctx).unpublish, false)
  assert.deepEqual(targetActions(published, { ...ctx, config: { features: { youtube_captions: true } } }),
    { editOnline: false, unpublish: false, replace: false, cover: false, captions: true })
})

test('saisie de départ : une vidéo sortie n’est plus planifiée', () => {
  const options = { publish_at: '2027-03-01T20:30:00Z', privacy_status: 'public' }
  assert.equal(initialOpts(options, false).visibility, 'scheduled')
  assert.equal(initialOpts(options, true).visibility, 'public')
})

test('champs figés : abonnés prévenus dès l’envoi, premier commentaire après la sortie', () => {
  assert.deepEqual(frozenOpts(false, false), [])
  assert.deepEqual(frozenOpts(false, true), ['notify'])
  assert.deepEqual(frozenOpts(true, true), ['notify', 'firstComment'])
  assert.deepEqual(withoutFrozen({ notify: false, title: 'x', firstComment: 'y' }, ['notify', 'firstComment']), { title: 'x' })
})

const WHEN = '2027-03-01T21:30'

test('PATCH : seulement les champs changés ; rien changé → null', () => {
  const initial = initialOpts(target().options, false)
  const base = { initial, initialWhen: WHEN, released: false, uploaded: false }
  assert.equal(targetPatch({ ...base, edited: initial, when: WHEN }), null)
  assert.deepEqual(targetPatch({ ...base, edited: { ...initial, title: 'Nouveau', tags: 'conte, grimm' }, when: WHEN }),
    { options: { title: 'Nouveau', tags: ['conte', 'grimm'] } })
  assert.deepEqual(targetPatch({ ...base, edited: { ...initial, title: '' }, when: WHEN }), { options: { title: null } })
  assert.deepEqual(targetPatch({ ...base, edited: initial, when: '2027-03-02T21:30' }), { scheduled_at: new Date('2027-03-02T21:30').toISOString() })
})

test('PATCH : « planifiée » sort à l’heure de la cible', () => {
  const initial = initialOpts(target().options, false)
  const body = targetPatch({ initial, initialWhen: WHEN, released: false, uploaded: true, edited: { ...initial, visibility: 'scheduled' }, when: WHEN })
  assert.deepEqual(body, { options: { publish_at: new Date(WHEN).toISOString() } })
  const scheduled = initialOpts({ ...target().options, publish_at: '2027-03-01T20:30:00Z' }, false)
  assert.equal(targetPatch({ initial: scheduled, initialWhen: WHEN, released: false, uploaded: true, edited: scheduled, when: WHEN }), null)
  assert.deepEqual(targetPatch({ initial: scheduled, initialWhen: WHEN, released: false, uploaded: true, edited: scheduled, when: '2027-03-02T21:30' }),
    { scheduled_at: new Date('2027-03-02T21:30').toISOString(), options: { publish_at: new Date('2027-03-02T21:30').toISOString() } })
})

test('PATCH après la sortie : ni heure, ni abonnés prévenus, ni premier commentaire ; visibilité et textes oui', () => {
  const initial = initialOpts(target({ status: 'PUBLISHED' }).options, true)
  const edited = { ...initial, notify: false, firstComment: 'Merci !', visibility: 'unlisted' as const, description: 'Chapitres' }
  assert.deepEqual(targetPatch({ initial, edited, initialWhen: WHEN, when: '2027-04-01T10:00', released: true, uploaded: true }),
    { options: { privacy_status: 'unlisted', description: 'Chapitres' } })
})

test('saisie refusée : mêmes contrôles que le composeur, sans la durée', () => {
  const o = initialOpts(target().options, false)
  assert.deepEqual(editProblems(o, WHEN, { youtube_max_duration_sec: 180 }), [])
  assert.deepEqual(editProblems({ ...o, kids: '' }, WHEN, null), ['indiquez si la vidéo est conçue pour les enfants.'])
  assert.deepEqual(editProblems({ ...o, visibility: 'scheduled' }, '', null), ['indiquez la date de sortie de la vidéo planifiée.'])
})
