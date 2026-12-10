// Threads et Pages Facebook dans la nouvelle publication et la fiche : natures (vidéo, image, texte, carrousel),
// réglages par réseau, problèmes, corps envoyé, affichage de la nature.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  accountProblems, buildBody, buildTarget, carouselRange, defaults, fromApiOptions, imageNameOf, kindAllows, kindProblem, offeredKinds,
  KIND_LABEL, recapOf, stepProblems, threadsLength, type ComposeState, type FacebookOpts, type ThreadsOpts,
} from './compose.ts'
import { diffsOf, editableText, isVideoPost, kindLabel, linkOk, manualTexts } from './sheet.ts'
import type { Account, CalendarItem, Config } from '../../lib/api'

const acc = (o: Partial<Account>): Account => ({ platform: 'threads', id: 1, name: 'th', can_publish: true, needs_reconnect: false, mode: 'api',
  avatar_url: null, stats_available: true, connected_at: null, stats: null, ...o })
const config: Config = { tiktok: true, youtube: true, instagram_api: true, part_size: 100, tiktok_title_max: 2200, youtube_title_max: 100,
  youtube_max_duration_sec: 180, youtube_daily_posts: 50, instagram_caption_max: 2200, instagram_max_duration_sec: 900, tiktok_stats: true, max_upload_bytes: 1000, threads_text_max: 500, threads_max_duration_sec: 300, threads_image_max_bytes: 8000,
  threads_carousel_max: 20, facebook_description_max: 5000, facebook_reel_max_sec: 90, facebook_image_max_bytes: 10000,
  post_kinds: { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'], carousel: ['threads'] } }
const state = (o: Partial<ComposeState> = {}): ComposeState => ({
  hasVideo: true, size: 100, duration: 30, title: 'T', chosen: [], opts: {}, creators: {}, when: 'at',
  at: new Date('2026-12-01T10:00:00Z'), sameTime: true, times: {}, ...o,
})
const now = new Date('2026-11-24T10:00:00Z').getTime()
const th = acc({}), fb = acc({ platform: 'facebook', id: 2, name: 'fb' }), tt = acc({ platform: 'tiktok', id: 3, name: 'tt' })

test('natures : qui accepte quoi (serveur, sinon règle par défaut)', () => {
  assert.equal(kindAllows(config, 'text', 'threads'), true)
  assert.equal(kindAllows(config, 'carousel', 'facebook'), false)
  assert.equal(kindAllows(null, 'image', 'facebook'), true)
  assert.equal(kindAllows(null, 'image', 'instagram'), false)
  assert.deepEqual(offeredKinds(config, [tt]), ['video'])
  assert.deepEqual(offeredKinds(config, [tt, fb]), ['video', 'image', 'text'])
  assert.deepEqual(offeredKinds(config, [th]), ['video', 'image', 'text', 'carousel'])
  assert.equal(kindProblem(config, 'text', 'tiktok'), 'Vidéo seulement')
  assert.equal(kindProblem(config, 'carousel', 'facebook'), 'Carrousel : Threads seulement')
  assert.equal(kindProblem(config, 'image', 'threads'), null)
  assert.deepEqual(carouselRange(config), [2, 20])
  assert.deepEqual(carouselRange(null), [2, 20])
})

test('réglages par défaut et options de l’assistant', () => {
  assert.deepEqual(defaults(th), { text: '', replyControl: 'everyone', topicTag: '', link: '' })
  assert.deepEqual(defaults(fb), { description: '', title: '', format: 'auto', link: '' })
  assert.deepEqual(fromApiOptions('threads:1', { text: 'Salut', reply_control: 'followers_only', topic_tag: 'piano' }, defaults(th)),
    { text: 'Salut', replyControl: 'followers_only', topicTag: 'piano', link: '' })
  assert.equal((fromApiOptions('facebook:2', { description: 'D', format: 'reel' }, defaults(fb)) as FacebookOpts).format, 'reel')
  assert.equal((fromApiOptions('facebook:2', { format: 'bizarre' }, defaults(fb)) as FacebookOpts).format, 'auto')
})

test('problèmes : nature, carrousel, texte Threads, publication texte Facebook', () => {
  // Un compte TikTok dans une publication texte : à retirer dès l'étape des comptes.
  const txt = stepProblems(state({ kind: 'text', hasVideo: true, chosen: [tt, th], opts: { 'tiktok:3': defaults(tt), 'threads:1': defaults(th) } }), config, now)
  assert.deepEqual(txt.targets, ['tt : vidéo seulement.'])
  assert.deepEqual(stepProblems(state({ kind: 'carousel', items: 1 }), config, now).content, ['Choisissez de 2 à 20 images ou vidéos.'])
  assert.deepEqual(stepProblems(state({ kind: 'carousel', items: 3 }), config, now).content, [])
  assert.deepEqual(stepProblems(state({ kind: 'image', hasVideo: false }), config, now).content, ['Choisissez une image.'])
  // La taille maximale d'upload ne vise que la vidéo ; une image a la limite de chaque réseau.
  assert.deepEqual(stepProblems(state({ kind: 'image', size: 9000 }), config, now).content, [])
  assert.deepEqual(accountProblems(th, { ...state({ kind: 'image', size: 9000 }), opts: { 'threads:1': defaults(th) } }, config),
    ['image trop lourde pour Threads (8000 o au plus).'])
  assert.deepEqual(accountProblems(fb, { ...state({ kind: 'image', size: 9000 }), opts: { 'facebook:2': defaults(fb) } }, config), [])
  // Threads : le texte envoyé (le sien, sinon la légende, sinon le titre) fait 500 caractères au plus.
  const long = 'x'.repeat(501)
  assert.deepEqual(accountProblems(th, { ...state({ caption: long }), opts: { 'threads:1': defaults(th) } }, config), ['texte trop long pour Threads (500 caractères au plus).'])
  assert.deepEqual(accountProblems(th, { ...state({ caption: long }), opts: { 'threads:1': { ...defaults(th), text: 'court' } as ThreadsOpts } }, config), [])
  // Un emoji compte pour plusieurs caractères : 497 lettres + 🎹 font 501 pour Threads.
  const emoji = 'x'.repeat(497) + '🎹'
  assert.equal(threadsLength(emoji), 501)
  assert.deepEqual(accountProblems(th, { ...state({ caption: emoji }), opts: { 'threads:1': defaults(th) } }, config), ['texte trop long pour Threads (500 caractères au plus).'])
  assert.deepEqual(accountProblems(th, { ...state({ caption: 'x'.repeat(496) + '🎹' }), opts: { 'threads:1': defaults(th) } }, config), [])
  assert.deepEqual(accountProblems(th, { ...state({ duration: 400 }), opts: { 'threads:1': defaults(th) } }, config), ['vidéo trop longue pour Threads (300 s au plus).'])
  assert.deepEqual(accountProblems(th, { ...state(), opts: { 'threads:1': { ...defaults(th), topicTag: 'a.b' } as ThreadsOpts } }, config),
    ['sujet : 50 caractères au plus, sans « . » ni « & ».'])
  // Facebook : une publication texte demande un texte ou un lien ; le Reel dure de 3 à 90 s.
  assert.deepEqual(accountProblems(fb, { ...state({ kind: 'text', caption: '' }), opts: { 'facebook:2': defaults(fb) } }, config), ['écrivez un texte ou ajoutez un lien.'])
  assert.deepEqual(accountProblems(fb, { ...state({ kind: 'text', caption: '' }), opts: { 'facebook:2': { ...defaults(fb), link: 'https://chapote.fr' } as FacebookOpts } }, config), [])
  assert.deepEqual(accountProblems(fb, { ...state({ kind: 'text', caption: '' }), opts: { 'facebook:2': { ...defaults(fb), link: 'chapote.fr' } as FacebookOpts } }, config),
    ['le lien doit commencer par https://.'])
  assert.deepEqual(accountProblems(fb, { ...state({ duration: 120 }), opts: { 'facebook:2': { ...defaults(fb), format: 'reel' } as FacebookOpts } }, config),
    ['un Reel Facebook dure de 3 s à 90 s.'])
  assert.deepEqual(accountProblems(fb, { ...state({ duration: 120 }), opts: { 'facebook:2': defaults(fb) } }, config), [])
})

test('corps envoyé : options Threads et Facebook, texte, image, carrousel', () => {
  const t: ThreadsOpts = { text: 'Bonjour', replyControl: 'mentioned_only', topicTag: '#piano', link: 'https://x.fr' }
  assert.deepEqual(buildTarget(th, t, state()).options, { text: 'Bonjour', reply_control: 'mentioned_only', topic_tag: 'piano' })
  assert.deepEqual(buildTarget(th, t, state({ kind: 'text' })).options.link, 'https://x.fr')
  assert.deepEqual(buildTarget(th, defaults(th), state()).options, {})
  assert.equal(buildTarget(th, { ...t, igStory: true }, state()).options.crossreshare_to_ig, true)
  const f: FacebookOpts = { description: 'Desc', title: 'Titre', format: 'video', link: 'https://x.fr' }
  assert.deepEqual(buildTarget(fb, f, state()).options, { description: 'Desc', title: 'Titre', format: 'video' })
  assert.deepEqual(buildTarget(fb, f, state({ kind: 'text' })).options, { description: 'Desc', link: 'https://x.fr' })
  const s = { ...state({ chosen: [th], kind: 'text' }), caption: 'c' }
  assert.deepEqual({ ...buildBody(null, s, { kind: 'none' }), targets: undefined }, { org_id: null, title: 'T', caption: 'c', kind: 'text', targets: undefined, video_size: 0 })
  const img = buildBody(null, { ...s, kind: 'image' }, { kind: 'file', name: 'a.png', size: 5 }) as Record<string, unknown>
  assert.equal(img.kind, 'image'); assert.equal(img.file_name, 'a.png'); assert.equal(img.video_size, 5)
  const car = buildBody(null, { ...s, kind: 'carousel' }, { kind: 'items', items: [{ name: 'a.jpg', size: 1 }, { name: 'b.mp4', size: 2 }] }) as Record<string, unknown>
  assert.deepEqual(car.items, [{ file_name: 'a.jpg', size: 1 }, { file_name: 'b.mp4', size: 2 }])
  // Vidéo : pas de `kind` (serveur plus ancien compris).
  assert.equal('kind' in buildBody(null, { ...s, kind: 'video' }, { kind: 'file', name: 'v.mp4', size: 9 }), false)
  assert.equal(imageNameOf('file:///x/IMG_1', null, 'image/png'), 'IMG_1.png')
  assert.equal(imageNameOf('file:///x/photo.jpeg', null, null), 'photo.jpeg')
})

test('récapitulatif avant l’envoi', () => {
  const common = { title: 'Titre', caption: '' }
  assert.deepEqual(recapOf({ platform: 'threads' }, defaults(th), common), [['Texte', 'Titre'], ['Qui peut répondre', 'Tout le monde']])
  assert.deepEqual(recapOf({ platform: 'facebook' }, { ...defaults(fb), link: 'https://x.fr' } as FacebookOpts, { title: 'T', caption: 'Hello' }, { kind: 'text' }),
    [['Description', 'Hello'], ['Lien', 'https://x.fr']])
})

test('fiche : nature, texte modifiable, lien, textes à copier', () => {
  assert.equal(kindLabel({ kind: 'video' }), null)
  assert.equal(kindLabel({}), null)
  assert.equal(kindLabel({ kind: 'text' }), 'Texte')
  assert.equal(kindLabel({ kind: 'carousel', item_count: 3 }), 'Carrousel · 3 éléments')
  assert.equal(isVideoPost({}), true)
  assert.equal(isVideoPost({ kind: 'image' }), false)
  assert.deepEqual(editableText({ platform: 'threads', options: {} }), { key: 'text', label: 'Texte Threads', max: 500 })
  assert.equal(editableText({ platform: 'facebook', options: {} })?.key, 'description')
  assert.equal(linkOk('threads', 'https://www.threads.com/@kiwi/post/DAbc12'), true)
  assert.equal(linkOk('threads', 'https://www.instagram.com/reel/DAbc12/'), false)
  assert.equal(linkOk('facebook', 'https://www.facebook.com/reel/123'), true)
  assert.equal(linkOk('facebook', 'https://www.tiktok.com/@a/video/1'), false)
  assert.deepEqual(manualTexts({ platform: 'threads', options: { text: 'Salut' } }, ''), [['Texte', 'Salut']])
  assert.deepEqual(manualTexts({ platform: 'facebook', options: { link: 'https://x.fr' } }, 'Commun'), [['Description', 'Commun'], ['Lien', 'https://x.fr']])
  const item: CalendarItem = { kind: 'target', platform: 'threads', status: 'SCHEDULED', options: { text: 'Propre', reply_control: 'followers_only', topic_tag: 'piano' },
    id: 1, post_id: 1, account_id: 1, account_name: 'th', scheduled_at: '2026-12-01T10:00:00Z', at: '2026-12-01T10:00:00Z', title: 'T', external_id: null,
    url: null, fail_reason: null, error_message: null, notice: null, published_at: null, can_edit: true, can_retry: false }
  assert.deepEqual(diffsOf(item, 'Commun'), [['Texte', 'Propre'], ['Qui peut répondre', 'Vos abonnés'], ['Sujet', 'piano']])
  assert.deepEqual(diffsOf({ ...item, platform: 'facebook', options: { description: 'Commun', format: 'reel' } }, 'Commun'), [['Format', 'Reel']])
})

test('document (LinkedIn) : libellé connu, jamais proposé dans l’app, même annoncé par le serveur', () => {
  const li = acc({ platform: 'linkedin', id: 4, name: 'li' })
  const withDoc: Config = { ...config, post_kinds: { ...config.post_kinds, image: ['linkedin'], text: ['linkedin'], carousel: ['linkedin'], document: ['linkedin'] } }
  assert.equal(KIND_LABEL.document, 'Document')
  assert.equal(kindAllows(withDoc, 'document', 'linkedin'), true)
  assert.deepEqual(offeredKinds(withDoc, [li]), ['video', 'image', 'text', 'carousel'])
  assert.ok(!offeredKinds(null, [li]).includes('document'))
})

test('accountProblems : les fichiers choisis vont au contrôle du réseau (LinkedIn : MOV, vidéo en carrousel, WebP)', () => {
  const li = acc({ platform: 'linkedin', id: 5, name: 'li' })
  const cfg: Config = { ...config, post_kinds: { ...config.post_kinds, video: [...(config.post_kinds?.video || []), 'linkedin'], image: ['linkedin'], carousel: ['linkedin'] } }
  const opts = { 'linkedin:5': defaults(li) }
  const st = (o: Partial<ComposeState>) => ({ ...state({ chosen: [li], opts, ...o }) })
  assert.deepEqual(accountProblems(li, st({ files: [{ name: 'clip.mov', mime: 'video/quicktime' }] }), cfg), ['vidéo MP4 seulement sur LinkedIn.'])
  assert.deepEqual(accountProblems(li, st({ files: [{ name: 'clip.mp4', mime: 'video/mp4' }] }), cfg), [])
  assert.deepEqual(accountProblems(li, st({ kind: 'image', files: [{ name: 'p.webp', mime: 'image/webp' }] }), cfg),
    ['image JPEG, PNG ou GIF seulement sur LinkedIn (pas de WebP).'])
  assert.deepEqual(accountProblems(li, st({ kind: 'carousel', files: [{ name: 'a.jpg', mime: 'image/jpeg' }, { name: 'b.mp4', mime: 'video/mp4' }] }), cfg),
    ['images seulement dans un carrousel LinkedIn (pas de vidéo).'])
  assert.deepEqual(accountProblems(li, st({}), cfg), [])
  assert.ok(stepProblems(st({ files: [{ name: 'clip.mov' }] }), cfg, now).options.some(p => p.endsWith('vidéo MP4 seulement sur LinkedIn.')))
})
