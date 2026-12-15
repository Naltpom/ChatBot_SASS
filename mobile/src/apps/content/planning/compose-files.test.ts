import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  DOCUMENT_MAX_BYTES, attachmentAccountProblems, attachmentFor, attachmentProblem, fileFormat, isAttachmentKind, isVideoFile, kindFormats,
} from './compose-files.ts'
import {
  accountKindProblem, accountProblems, buildBody, buildTarget, defaults, kindProblem, mediaFacts, offeredKinds, recapOf, stepProblems,
  type ComposeState,
} from './compose.ts'
import type { Account, Config } from '../../../lib/api'
import type { PickedVideo } from './compose-pickers'

const MB = 1024 ** 2
const fmtSec = (n: number) => `${n} s`
const fmtBytes = (n: number) => `${n / MB} Mo`
const acc = (o: Partial<Account>): Account => ({ platform: 'instagram', id: 1, name: 'ig', can_publish: true, needs_reconnect: false, mode: 'api',
  avatar_url: null, stats_available: true, connected_at: null, stats: null, ...o })
const config: Config = { max_upload_bytes: 1024 * MB, youtube_max_duration_sec: 180, instagram_max_duration_sec: 900, tiktok: true, youtube: true,
  instagram_api: true, part_size: 100, tiktok_title_max: 2200, youtube_title_max: 100, youtube_daily_posts: 50, instagram_caption_max: 2200,
  tiktok_stats: true, post_kinds: { video: ['tiktok', 'instagram', 'facebook', 'linkedin'], image: ['instagram', 'facebook', 'linkedin'], text: [], carousel: [],
    story: ['instagram', 'facebook'], document: ['linkedin'] } }
const picked = (o: Partial<PickedVideo>): PickedVideo => ({ uri: 'file:///a', name: 'a.jpg', size: MB, duration: null, mime: 'image/jpeg', ...o })
const photo = picked({}), clip = picked({ name: 'b.mp4', mime: 'video/mp4', size: 50 * MB, duration: 20 }), pdf = picked({ name: 'c.pdf', mime: 'application/pdf' })
const none = { video: null, asset: null, image: null, sound: null, items: [], attachment: null }
const state = (o: Partial<ComposeState> = {}): ComposeState => ({
  hasVideo: true, size: null, duration: null, title: 'T', chosen: [], opts: {}, creators: {}, when: 'at',
  at: new Date('2026-12-01T10:00:00Z'), sameTime: true, times: {}, ...o,
})
const now = new Date('2026-11-24T10:00:00Z').getTime()

test('format d’un fichier : type MIME d’abord, puis extension', () => {
  assert.equal(fileFormat({ name: 'x.bin', mime: 'image/webp' }), 'WebP')
  assert.equal(fileFormat({ name: 'X.MOV', mime: null }), 'MOV')
  assert.equal(fileFormat({ name: 'doc.pdf' }), 'PDF')
  assert.equal(fileFormat({ name: 'x.heic', mime: 'image/heic' }), null)
  assert.ok(isVideoFile(clip) && !isVideoFile(photo))
  assert.ok(isAttachmentKind('story') && isAttachmentKind('document') && !isAttachmentKind('image'))
  assert.deepEqual(kindFormats('story'), ['JPEG', 'PNG', 'WebP', 'MP4', 'MOV'])
  assert.deepEqual(kindFormats('document'), ['PDF'])
  assert.equal(DOCUMENT_MAX_BYTES, 100 * MB)
})

test('fichier d’une story ou d’un document : manquant ou de la mauvaise nature', () => {
  assert.equal(attachmentProblem('story', null), 'Choisissez une photo ou une vidéo.')
  assert.equal(attachmentProblem('story', pdf), 'Story : une photo (JPEG, PNG, WebP) ou une vidéo (MP4, MOV).')
  assert.equal(attachmentProblem('story', clip), null)
  assert.equal(attachmentProblem('document', null), 'Choisissez un document PDF.')
  assert.equal(attachmentProblem('document', photo), 'Document PDF seulement.')
  assert.equal(attachmentProblem('document', pdf), null)
})

test('limites du référentiel par réseau : format, durée, poids', () => {
  const run = (kind: 'story' | 'document', p: string, f: PickedVideo) => attachmentAccountProblems(kind, p, f, fmtSec, fmtBytes)
  assert.deepEqual(run('story', 'instagram', clip), [])
  assert.deepEqual(run('story', 'instagram', { ...clip, duration: 61 }), ['vidéo de 3 s à 60 s sur ce réseau.'])
  assert.deepEqual(run('story', 'instagram', { ...clip, duration: 2 }), ['vidéo de 3 s à 60 s sur ce réseau.'])
  assert.deepEqual(run('story', 'instagram', { ...clip, size: 101 * MB }), ['fichier trop lourd (100 Mo au plus sur ce réseau).'])
  assert.deepEqual(run('story', 'facebook', { ...clip, size: 101 * MB }), [])
  assert.deepEqual(run('story', 'instagram', { ...photo, size: 9 * MB }), ['image trop lourde (8 Mo au plus sur ce réseau).'])
  assert.deepEqual(run('story', 'facebook', { ...photo, size: 9 * MB }), [])
  assert.deepEqual(run('story', 'facebook', picked({ name: 'a.webp', mime: 'image/webp' })),
    ['format WebP refusé sur ce réseau (JPEG, PNG, MP4, MOV seulement).'])
  assert.deepEqual(run('document', 'linkedin', { ...pdf, size: 101 * MB }), ['fichier trop lourd (100 Mo au plus sur ce réseau).'])
  assert.deepEqual(run('story', 'tiktok', clip), [])
})

test('natures proposées : story et document quand le serveur les annonce et qu’un compte les accepte', () => {
  const ig = acc({}), li = acc({ platform: 'linkedin', id: 2, name: 'li' }), tt = acc({ platform: 'tiktok', id: 3, name: 'tt' })
  assert.deepEqual(offeredKinds(config, [ig, li]), ['video', 'image', 'story', 'document'])
  assert.deepEqual(offeredKinds(config, [tt]), ['video'])
  assert.ok(!offeredKinds({ post_kinds: { ...config.post_kinds, story: undefined, document: undefined } }, [ig, li]).some(isAttachmentKind))
  assert.ok(!offeredKinds(null, [ig, li]).some(isAttachmentKind))
  assert.equal(kindProblem(config, 'story', 'tiktok'), 'Story : Instagram et Facebook seulement')
  assert.equal(kindProblem(config, 'document', 'instagram'), 'Document : LinkedIn seulement')
  assert.equal(accountKindProblem(config, 'story', acc({ mode: 'routine' })), 'Reel seulement : compte géré par la routine')
  assert.equal(accountKindProblem(config, 'video', acc({ mode: 'routine' })), null)
  assert.equal(accountKindProblem(config, 'story', ig), null)
})

test('état du média : le fichier de la story ou du document compte comme média choisi', () => {
  assert.deepEqual(mediaFacts('story', { ...none, attachment: clip }), { hasVideo: true, size: clip.size, duration: 20, files: [clip] })
  assert.deepEqual(mediaFacts('document', none), { hasVideo: false, size: null, duration: null, files: [] })
  assert.deepEqual(mediaFacts('image', { ...none, image: photo }), { hasVideo: true, size: photo.size, duration: null, files: [photo] })
  assert.deepEqual(mediaFacts('text', none), { hasVideo: true, size: null, duration: null, files: [] })
  assert.deepEqual(mediaFacts('video', { ...none, asset: { duration_sec: 12 } }), { hasVideo: true, size: null, duration: 12, files: [] })
  assert.deepEqual(mediaFacts('audio', { ...none, sound: picked({ name: 's.mp3', mime: 'audio/mpeg' }) }), { hasVideo: true, size: MB, duration: null, files: [] })
})

test('story : problèmes, cible sans texte ni réglage, récapitulatif', () => {
  const ig = acc({}), fb = acc({ platform: 'facebook', id: 5, name: 'fb' }), opts = { 'instagram:1': defaults(ig), 'facebook:5': defaults(fb) }
  const s = state({ kind: 'story', chosen: [ig, fb], opts, ...mediaFacts('story', { ...none, attachment: { ...clip, duration: 90 } }) })
  const sp = stepProblems(s, config, now)
  assert.deepEqual(sp.content, [])
  assert.deepEqual(sp.options, ['ig : vidéo de 3 s à 60 s sur ce réseau.', 'fb : vidéo de 3 s à 60 s sur ce réseau.'])
  assert.deepEqual(stepProblems(state({ kind: 'story', ...mediaFacts('story', none) }), config, now).content.slice(0, 1), ['Choisissez une photo ou une vidéo.'])
  // Le Reel d'Instagram (durée de 3 s à 15 min) ne s'applique pas à une story.
  assert.deepEqual(accountProblems(ig, { ...s, ...mediaFacts('story', { ...none, attachment: photo }) }, config), [])
  const routine = acc({ id: 9, mode: 'routine' })
  assert.deepEqual(stepProblems({ ...s, chosen: [routine], opts: { 'instagram:9': defaults(routine) } }, config, now).targets,
    ['ig : reel seulement : compte géré par la routine.'])
  const own = { ...defaults(ig), text: 'légende' }
  assert.deepEqual(buildTarget(ig, own, { ...s, kind: 'story' }).options, {})
  const body = buildBody(null, { ...s, caption: 'x' }, { kind: 'file', name: clip.name, size: clip.size })
  assert.equal(body.kind, 'story')
  assert.deepEqual(recapOf(ig, own, { title: 'T', caption: 'x' }, { kind: 'story' }), [['Nature', 'Story (24 h, sans légende)']])
})

test('document : fichier PDF, règles du texte LinkedIn gardées, titre du document au récapitulatif', () => {
  const li = acc({ platform: 'linkedin', id: 2, name: 'li' }), opts = { 'linkedin:2': defaults(li) }
  const s = state({ kind: 'document', chosen: [li], opts, caption: 'x'.repeat(3001), ...mediaFacts('document', { ...none, attachment: photo }) })
  const sp = stepProblems(s, config, now)
  assert.deepEqual(sp.content, ['Document PDF seulement.'])
  assert.ok(sp.options.includes('li : texte trop long pour LinkedIn (3000 caractères au plus).'))
  assert.ok(sp.options.includes('li : format JPEG refusé sur ce réseau (PDF seulement).'))
  const recap = recapOf(li, defaults(li), { title: ' Mon guide ', caption: '' }, { kind: 'document' })
  assert.deepEqual(recap.at(-1), ['Titre du document', 'Mon guide'])
})

test('fichier joint rattaché à son type : perdu en passant de la story au document, ou à un type sans fichier joint', () => {
  assert.equal(attachmentFor({ kind: 'story', file: photo }, 'story'), photo)
  assert.equal(attachmentFor({ kind: 'story', file: photo }, 'document'), null)
  assert.equal(attachmentFor({ kind: 'document', file: pdf }, 'story'), null)
  assert.equal(attachmentFor({ kind: 'story', file: photo }, 'video'), null)
  assert.equal(attachmentFor({ kind: 'video', file: clip }, 'video'), null)
  assert.equal(attachmentFor(null, 'story'), null)
})
