import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  byDay, dayCount, dayKey, dayRows, filterByStatus, parseStatusFilter, filterItems, groupItems, matchesStatus, groupOf, navPostIds, openTarget, periodSummary, pillOf, postIdOf, rowNote, rowSide,
  searchSections, shiftKey, shortTitle, startOfWeek, stateOf, weekKeys, weekRange,
} from './calendar.ts'
import { diffsOf, editableText, editOpen, initialOpen, loadedFor, postItems, postWindow, splitCommon, tiktokLinkOk, linkOk, manualTexts, postReferences, sheetCards, targetEditMode, targetTextPatch } from './sheet.ts'
import {
  accountProblems, buildBody, buildTarget, kindProblem, offeredKinds, recapOf, dateOrder, fromParts, postOrg, earliestSlot, daySlots, toSlot, stepProblems, needsOptions, nearbyPosts, tooClose, unavailable, captionCount, defaults, fileNameOf, landingDay, nextHour, parseCollaborators, problems,
  type ComposeState, type TikTokOpts, type YouTubeOpts,
} from './compose.ts'
import type { Account, CalendarItem, Config, CreatorInfo, Group, Post } from '../../../lib/api'
import type { PodcastOpts, ThreadsOpts } from '../../../lib/platforms.ts'

type TargetItem = Extract<CalendarItem, { kind: 'target' }>
type VideoItem = Extract<CalendarItem, { kind: 'video' }>

const target = (o: Partial<TargetItem> = {}): TargetItem => ({
  kind: 'target', id: 1, post_id: 10, platform: 'tiktok', account_id: 1, account_name: 'a', scheduled_at: '2026-11-24T18:00:00Z',
  at: '2026-11-24T18:00:00Z', options: {}, status: 'SCHEDULED', external_id: null, url: null, fail_reason: null, error_message: null,
  notice: null, published_at: null, can_edit: true, can_retry: false, title: 'Titre', group: 'p10', ...o,
})
const video = (o: Partial<VideoItem> = {}): VideoItem => ({
  kind: 'video', id: 5, platform: 'youtube', account_id: 2, account_name: 'b', external_id: 'x', title: 'Vidéo', url: null,
  thumbnail_url: null, published_at: '2026-11-20T10:00:00Z', at: '2026-11-20T10:00:00Z', duration_sec: 30, views: 1200,
  likes: 3, comments: 1, shares: null, saves: null, via_chapote: false, group: 'tvidéo|2026-11-20', ...o,
})

test('semaine, jours et clés', () => {
  assert.equal(dayKey(startOfWeek(new Date(2026, 10, 26))), '2026-11-23')         // jeudi → lundi
  assert.deepEqual(weekKeys('2026-11-29'), ['2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26', '2026-11-27', '2026-11-28', '2026-11-29'])
  assert.equal(shiftKey('2026-11-30', 1), '2026-12-01')
  assert.equal(shiftKey('2026-03-01', -1), '2026-02-28')
  const [s, e] = weekRange('2026-11-25')
  assert.equal(dayKey(s), '2026-11-23'); assert.equal(dayKey(e), '2026-11-30')
})

test('états et pastilles', () => {
  assert.equal(stateOf(video()), 'done')
  assert.equal(stateOf(target()), 'planned')
  assert.equal(stateOf(target({ status: 'FAILED' })), 'failed')
  assert.equal(stateOf(target({ status: 'PUBLISHED' })), 'done')
  assert.equal(pillOf(target({ status: 'INBOX' })), 'draft')
  assert.equal(stateOf(target({ status: 'INBOX' })), 'planned')
  // À publier à la main (Administration → Diffusion) : pastille orange, « à faire », note sous la ligne.
  assert.equal(pillOf(target({ status: 'MANUAL' })), 'manual')
  assert.equal(matchesStatus(target({ status: 'MANUAL' }), 'action'), true)
  assert.equal(matchesStatus(target({ status: 'MANUAL' }), 'planned'), false)
  // En pause faute de droit : reste visible, « à faire ».
  assert.equal(stateOf(target({ status: 'PAUSED' })), 'planned')
  assert.equal(matchesStatus(target({ status: 'PAUSED' }), 'action'), true)
  assert.deepEqual(filterItems([target({ status: 'PAUSED' })]).length, 1)
})

test('titre court', () => {
  assert.equal(shortTitle('Clair de lune #piano #debussy\nsuite'), 'Clair de lune')
  assert.equal(shortTitle('\n  #seul'), '#seul')
  assert.equal(shortTitle('x'.repeat(100)).length, 80)
})

test('filtres, jours et groupes', () => {
  const list = [target(), target({ id: 2, platform: 'instagram', account_id: 3 }), target({ id: 3, status: 'CANCELLED' }), video()]
  assert.equal(filterItems(list).length, 3)
  assert.equal(filterItems(list, ['youtube']).length, 1)
  assert.equal(filterItems(list, [], 'planned').length, 2)
  assert.equal(filterItems(list, [], 'done').length, 1)
  const days = byDay(filterItems(list))
  assert.equal(days.get(dayKey(new Date('2026-11-24T18:00:00Z')))?.length, 2)
  const groups = groupItems(filterItems(list))
  assert.equal(groups.length, 2)
  assert.equal(groups[1].items.length, 2)
  // Jamais deux fois le même compte dans un groupe.
  assert.equal(groupItems([target(), target({ id: 9 })]).length, 2)
  // Sauf les versions d'un Reel d'essai Instagram (même publication) : une seule ligne.
  const ig: Partial<TargetItem> = { platform: 'instagram', group: 'p20', post_id: 20 }
  assert.equal(groupItems([target({ ...ig, options: { trial: 'auto' } }), target({ ...ig, id: 11, post_id: 21, variant_of: 20, options: { trial: 'auto' } }),
    target({ ...ig, id: 12, post_id: 22, variant_of: 20, options: { trial: 'auto' } })]).length, 1)
  // Même titre, plus de 6 h d'écart : deux lignes.
  assert.equal(groupItems([video(), video({ id: 6, platform: 'tiktok', at: '2026-11-20T20:00:00Z' })]).length, 2)
  assert.equal(groupItems([video(), video({ id: 6, platform: 'tiktok', at: '2026-11-20T12:00:00Z' })]).length, 1)
})

test('ouverture d’une ligne', () => {
  const [g] = groupItems([target()])
  assert.equal(postIdOf(g), 10)
  assert.deepEqual(openTarget(g), { pathname: '/post/[id]', id: '10' })
  const [v] = groupItems([video()])
  assert.equal(postIdOf(v), null)
  assert.deepEqual(openTarget(v), { pathname: '/video/[id]', id: '5' })
  const [pv] = groupItems([video({ group: 'p42' })])
  assert.deepEqual(openTarget(pv), { pathname: '/post/[id]', id: '42' })
})

test('navPostIds : publications dans l’ordre de la liste, vidéos hors Chapote sautées, une fois chacune', () => {
  const gs = groupItems([
    target({ id: 1, post_id: 20, group: 'p20', at: '2026-11-24T08:00:00Z' }),
    video({ id: 7, group: 'tautre|2026-11-24', at: '2026-11-24T09:00:00Z' }),
    target({ id: 2, post_id: 10, group: 'p10', at: '2026-11-24T10:00:00Z' }),
    target({ id: 3, post_id: 20, group: 'p20', at: '2026-11-24T19:00:00Z' }),
    video({ id: 8, group: 'p30', at: '2026-11-24T20:00:00Z' }),
  ])
  assert.equal(gs.length, 5)
  assert.deepEqual(navPostIds(gs), [20, 10, 30])
  assert.deepEqual(navPostIds([...gs].reverse()), [30, 20, 10])
  assert.deepEqual(navPostIds(groupItems([video()])), [])
  assert.deepEqual(navPostIds([]), [])
})

test('résumés, notes et groupe', () => {
  const label = (p: string) => p.toUpperCase()
  const [failed] = groupItems([target({ status: 'FAILED', error_message: 'Jeton expiré' })])
  assert.deepEqual(rowSide(failed), { text: '1 échec', err: true })
  assert.deepEqual(rowNote(failed, label), { text: 'TIKTOK : Jeton expiré', tone: 'danger' })
  const [draft] = groupItems([target({ status: 'INBOX' })])
  assert.equal(rowNote(draft, label)?.tone, 'warn')
  assert.equal(rowSide(draft).text, 'à publier')
  const [paused] = groupItems([target({ status: 'PAUSED', fail_reason: 'platform_off' })])
  assert.deepEqual(rowNote(paused, label), { text: 'En pause : droits', tone: 'warn' })
  const [v] = groupItems([video()])
  assert.deepEqual(rowSide(v, n => `${n}`), { text: '', err: false, views: '1200' })
  assert.deepEqual(periodSummary([video(), target()]), { done: 1, planned: 1, views: 1200 })
  const groups: Group[] = [{ id: 1, name: 'A', color: 'blue', accounts: [{ platform: 'youtube', id: 2 }] }]
  assert.equal(groupOf([video()], groups)?.name, 'A')
  assert.equal(groupOf([target()], groups), null)
  const s = searchSections([video(), target()])
  assert.equal(s[0].day > s[1].day, true)
})

test('fiche : légende commune et différences', () => {
  assert.deepEqual(splitCommon('Bonjour #a #b #a'), { body: 'Bonjour', tags: ['#a', '#b'] })
  const yt = target({ platform: 'youtube', options: { title: 'T', tags: ['x', 'y'], privacy_status: 'unlisted', made_for_kids: true, description: 'commun' } })
  assert.deepEqual(diffsOf(yt, 'commun'), [['Titre YouTube', 'T'], ['Mots-clés', 'x, y'], ['Visibilité', 'Non répertoriée · pour enfants']])
  assert.deepEqual(diffsOf(target({ options: { title: 'autre', mode: 'draft' } }), 'commun'), [['Légende', 'autre'], ['Envoi', 'Brouillon dans l’app TikTok']])
  assert.deepEqual(diffsOf(target({ status: 'INBOX', options: { title: 'autre', mode: 'draft' } }), 'commun'), [])
  assert.deepEqual(diffsOf(video(), 'x'), [])
  assert.equal(editableText({ platform: 'tiktok', options: { mode: 'draft' } }), null)
  assert.equal(editableText({ platform: 'youtube', options: {} })?.key, 'title')
  assert.equal(editableText({ platform: 'instagram', options: {} })?.key, 'caption')
  assert.equal(tiktokLinkOk(''), true)
  assert.equal(tiktokLinkOk('https://vm.tiktok.com/abc'), true)
  assert.equal(tiktokLinkOk('https://example.com'), false)
})

test('fiche : modification d’une cible programmée ou en brouillon, jamais partie', () => {
  assert.equal(targetEditMode({ status: 'SCHEDULED' }), 'scheduled')
  assert.equal(targetEditMode({ status: 'DRAFT' }), 'draft')
  for (const status of ['PUBLISHED', 'FAILED', 'PUBLISHING', 'DISPATCHING', 'AWAITING_ROUTINE', 'INBOX', 'MANUAL', 'CANCELLED']) {
    assert.equal(targetEditMode({ status }), null, status)
  }
  const when = new Date('2026-12-24T17:30:00Z')
  assert.deepEqual(targetTextPatch(when, { key: 'caption' }, 'Bonjour'), { scheduled_at: '2026-12-24T17:30:00.000Z', options: { caption: 'Bonjour' } })
  assert.deepEqual(targetTextPatch(null, { key: 'caption' }, 'Bonjour'), { options: { caption: 'Bonjour' } })
  assert.deepEqual(targetTextPatch(null, null, ''), {})
})

test('fiche : seule une carte dépliée en cours de modification retient la publication', () => {
  assert.equal(editOpen(true, true, false), true)
  assert.equal(editOpen(true, false, true), true)
  assert.equal(editOpen(true, false, false), false)
  assert.equal(editOpen(false, true, false), false)
  assert.equal(editOpen(false, false, true), false)
})

test('fiche : éléments du post', () => {
  const first = { ...target(), kind: undefined, at: undefined }
  const post: Post = { id: 10, title: 'Titre', caption: null, file_name: null, video_size: 0, duration_sec: null, status: 'scheduled', has_media: true,
    created_at: '2026-11-24T17:00:00Z', targets: [
    first,
    { ...target({ id: 2, platform: 'youtube', account_id: 2, status: 'PUBLISHED', published_at: '2026-11-24T18:01:00Z' }) },
    { ...target({ id: 3, platform: 'instagram', account_id: 4, status: 'CANCELLED' }) },
  ] }
  const cal = [target(), video({ group: 'p10', account_id: 2, at: '2026-11-24T18:02:00Z' }), target({ id: 77, group: 'p11' })]
  const items = postItems(post, cal)
  assert.deepEqual(items.map(i => `${i.kind}-${i.id}`), ['target-1', 'video-5'])
  const w = postWindow(post)
  assert.ok(w)
  assert.ok(w[0] < new Date('2026-11-24T18:00:00Z') && w[1] > new Date('2026-11-24T18:01:00Z'))
  assert.equal(initialOpen([target({ status: 'FAILED', id: 4 }), video()]), 'target-4')
  assert.equal(initialOpen([video()]), 'video-5')
  assert.equal(initialOpen([video(), target()]), null)
})

test('fiche : version d’essai affichée seulement avec ses propres données', () => {
  const v2 = { id: 12, title: 'V2' }
  assert.equal(loadedFor(v2, 12), v2)
  // V3 choisie pendant que le chargeur rend encore V2 : rien, pas la vidéo de V2 sous le nom de V3.
  assert.equal(loadedFor(v2, 13), null)
  assert.equal(loadedFor(null, 12), null)
  assert.equal(loadedFor(v2, null), null)
})

test('fiche : brouillon partiel, cartes des cibles déjà parties gardées', () => {
  const items = [target({ id: 1, status: 'DRAFT' }), target({ id: 2, status: 'PUBLISHED' }), target({ id: 3, status: 'SCHEDULED' }), video()]
  assert.deepEqual(sheetCards(items, true).map(i => `${i.kind}-${i.id}`), ['target-2', 'target-3', 'video-5'])
  assert.equal(sheetCards(items, false).length, 4)
  assert.deepEqual(sheetCards([target({ id: 1, status: 'DRAFT' })], true), [])
})

const acc = (o: Partial<Account>): Account => ({ platform: 'tiktok', id: 1, name: 'tt', can_publish: true, needs_reconnect: false, mode: 'api',
  avatar_url: null, stats_available: true, connected_at: null, stats: null, ...o })
const config: Config = { max_upload_bytes: 1000, youtube_max_duration_sec: 180, instagram_max_duration_sec: 900, tiktok: true, youtube: true, instagram_api: true,
  part_size: 100, tiktok_title_max: 2200, youtube_title_max: 100, youtube_daily_posts: 50, instagram_caption_max: 2200, tiktok_stats: true }
const state = (o: Partial<ComposeState> = {}): ComposeState => ({
  hasVideo: true, size: 100, duration: 30, title: 'T', chosen: [], opts: {}, creators: {}, when: 'at',
  at: new Date('2026-12-01T10:00:00Z'), sameTime: true, times: {}, ...o,
})
const now = new Date('2026-11-24T10:00:00Z').getTime()

test('nouvelle publication : problèmes', () => {
  assert.deepEqual(problems(state({ hasVideo: false, title: ' ' }), config, now),
    ['Choisissez une vidéo.', 'Donnez un titre à la publication.', 'Choisissez au moins un compte.'])
  const tt = acc({}), yt = acc({ platform: 'youtube', id: 2, name: 'yt' }), ig = acc({ platform: 'instagram', id: 3, name: 'ig' })
  const ci: CreatorInfo = { can_post: true, creator: { nickname: null, username: null, avatar_url: null, comment_disabled: false, duet_disabled: false, stitch_disabled: false,
    max_video_post_duration_sec: 20, privacy_level_options: [] } }
  const p = problems(state({ size: 5000, chosen: [tt, yt, ig], opts: { 'tiktok:1': defaults(tt), 'youtube:2': defaults(yt), 'instagram:3': { ...defaults(ig), collaborators: 'a b c d' } },
    creators: { 'tiktok:1': ci }, duration: 200 }), config, now)
  assert.ok(p.includes('Vidéo trop volumineuse (1000 o au plus).'))
  assert.ok(p.includes('tt : vidéo trop longue (20 s au plus sur ce compte).'))
  assert.ok(p.includes('tt : choisissez qui peut voir la vidéo.'))
  assert.ok(p.includes('yt : indiquez si la vidéo est conçue pour les enfants.'))
  assert.ok(p.includes('yt : vidéo trop longue pour un Short (3 min au plus).'))
  const long = problems(state({ chosen: [yt], opts: { 'youtube:2': { ...defaults(yt), kids: 'no' } as YouTubeOpts }, duration: 200 }),
    { ...config, youtube_long_max_duration_sec: 43200 }, now)
  assert.deepEqual(long.filter(x => x.startsWith('yt : ')), [])
  const longConfig = { ...config, youtube_long_max_duration_sec: 43200 }
  const ytOpts = { 'youtube:2': { ...defaults(yt), kids: 'no' } as YouTubeOpts }
  assert.deepEqual(accountProblems({ ...yt, long_uploads: 'eligible' }, { opts: ytOpts, creators: {}, duration: 1000 }, longConfig),
    ['chaîne YouTube non vérifiée : 15 min au plus (vérification dans YouTube Studio).'])
  assert.deepEqual(accountProblems({ ...yt, long_uploads: 'allowed' }, { opts: ytOpts, creators: {}, duration: 1000 }, longConfig), [])
  assert.ok(p.includes('ig : 3 collaborateurs au plus.'))
  assert.deepEqual(problems(state({ at: new Date(now - 3600e3) }), config, now).includes("L'heure choisie est déjà passée."), true)
  assert.deepEqual(problems(state({ chosen: [tt], opts: { 'tiktok:1': defaults(tt) }, creators: { 'tiktok:1': 'loading' } }), config, now),
    ['tt : options du compte en cours de lecture…'])
  const brand = { ...(defaults(tt) as TikTokOpts), privacy: 'PUBLIC_TO_EVERYONE', commercial: true }
  assert.deepEqual(problems(state({ chosen: [tt], opts: { 'tiktok:1': brand }, creators: { 'tiktok:1': ci }, duration: 10 }), config, now),
    ["tt : indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux."])
})

test('nouvelle publication : corps envoyé', () => {
  const tt = acc({}), yt = acc({ platform: 'youtube', id: 2 }), ig = acc({ platform: 'instagram', id: 3 })
  const t: TikTokOpts = { ...(defaults(tt) as TikTokOpts), privacy: 'SELF_ONLY', commercial: true, yourBrand: true, text: 'à moi' }
  assert.deepEqual(buildTarget(tt, t, state()).options, { mode: 'direct', privacy_level: 'SELF_ONLY', allow_comment: false, allow_duet: false,
    allow_stitch: false, brand_organic: true, brand_content: false, title: 'à moi' })
  assert.equal(buildTarget(tt, { ...t, mode: 'draft' }, state()).options.privacy_level, null)
  const y: YouTubeOpts = { ...(defaults(yt) as YouTubeOpts), kids: 'no', tags: 'a, b,,c ' }
  assert.deepEqual(buildTarget(yt, y, state()).options, { title: null, description: null, tags: ['a', 'b', 'c'], category_id: '10',
    default_language: null, default_audio_language: null, privacy_status: 'public', publish_at: null, license: 'youtube', embeddable: true,
    public_stats_viewable: true, made_for_kids: false, synthetic_media: false, recording_date: null, paid_product_placement: false,
    notify_subscribers: true, playlists: [], first_comment: null })
  assert.deepEqual(buildTarget(ig, { text: '', feed: false, collaborators: '@x, y' }, state()).options, { share_to_feed: false, collaborators: ['x', 'y'] })
  // Miniature : instant de la vidéo choisi par compte (TikTok direct, Instagram sauf image envoyée à part).
  assert.equal(buildTarget(tt, { ...t, coverMs: 41500.4 }, state()).options.cover_timestamp_ms, 41500)
  assert.equal('cover_timestamp_ms' in buildTarget(tt, { ...t, mode: 'draft', coverMs: 1000 }, state()).options, false)
  assert.equal(buildTarget(ig, { text: '', feed: true, collaborators: '', coverMs: 2000 }, state()).options.thumb_offset_ms, 2000)
  assert.equal('thumb_offset_ms' in buildTarget(ig, { text: '', feed: true, collaborators: '', coverMs: 2000 }, { ...state(), coverImage: true }).options, false)
  assert.equal(buildTarget(ig, defaults(ig), state({ when: 'now' })).scheduled_at, null)
  const own = new Date('2026-12-02T08:00:00Z')
  assert.equal(buildTarget(ig, defaults(ig), state({ sameTime: false, times: { 'instagram:3': own } })).scheduled_at, own.toISOString())
  const body = buildBody(7, { ...state({ chosen: [ig] }), caption: 'c', title: ' T ' }, { kind: 'file', name: 'v.mp4', size: 99 })
  assert.deepEqual({ ...body, targets: undefined }, { org_id: 7, title: 'T', caption: 'c', targets: undefined, file_name: 'v.mp4', video_size: 99 })
  const fromAsset = buildBody(null, { ...state({ chosen: [ig] }), caption: '' }, { kind: 'asset', id: 4 }) as Record<string, unknown>
  assert.equal(fromAsset.asset_id, 4); assert.equal(fromAsset.file_name, undefined)
  const withRights = buildBody(null, { ...state({ chosen: [ig] }), caption: '', rights: 'protected', rightsNote: '  reprise  ' }, { kind: 'asset', id: 4 }) as Record<string, unknown>
  assert.equal(withRights.rights, 'protected'); assert.equal(withRights.rights_note, 'reprise')
  assert.equal('rights' in fromAsset, false)
})

test('nouvelle publication : utilitaires', () => {
  assert.deepEqual(captionCount('a #b #c'), { chars: 7, tags: 2 })
  assert.deepEqual(parseCollaborators('@a, b  a;c'), ['a', 'b', 'c'])
  assert.equal(nextHour(new Date(2026, 0, 1, 9, 20)).getHours(), 10)
  assert.equal(nextHour(new Date(2026, 0, 1, 9, 20)).getMinutes(), 0)
  assert.equal(fileNameOf('file:///x/IMG_1.MOV'), 'IMG_1.MOV')
  assert.equal(fileNameOf('file:///x/abc', null, 'video/quicktime'), 'abc.mov')
  assert.equal(fileNameOf('content://x/123', 'clip.mp4'), 'clip.mp4')
  assert.equal(landingDay({ when: 'now', at: new Date(), sameTime: true, times: {}, chosen: [] }, new Date(2026, 4, 3, 12)), '2026-05-03')
  assert.equal(landingDay({ when: 'at', at: new Date(2026, 4, 9, 12), sameTime: true, times: {}, chosen: [] }), '2026-05-09')
})

test('publication : espace des comptes choisis, comptes en lecture seule', () => {
  assert.deepEqual(postOrg([{ org_id: 12 }, { org_id: 12 }], null), { org: 12, mixed: false })
  assert.deepEqual(postOrg([{ org_id: null }], 5), { org: null, mixed: false })
  assert.equal(postOrg([{ org_id: 12 }, { org_id: null }], null).mixed, true)
  assert.deepEqual(postOrg([], 7), { org: 7, mixed: false })
  assert.equal(unavailable({ can_publish: true, needs_reconnect: false, role: 'viewer' }), 'Lecture seule')
  assert.equal(unavailable({ can_publish: true, needs_reconnect: false, role: 'editor' }), null)
  assert.equal(unavailable({ can_publish: false, needs_reconnect: false, role: 'editor', can_post: false, blocked_reason: 'platform_off' }), 'Réseau fermé pour ce compte')
})

test('compose : problèmes par étape, réglages obligatoires, publications proches', () => {
  const now = Date.parse('2026-05-01T10:00:00Z')
  const yt = acc({ platform: 'youtube', id: 2, name: 'YT' })
  const base = { hasVideo: false, size: null, duration: null, title: '', chosen: [yt], opts: { 'youtube:2': defaults(yt) }, creators: {},
    when: 'at' as const, at: new Date(now - 3600e3), sameTime: true, times: {} }
  const p = stepProblems(base, null, now)
  assert.deepEqual(p.content, ['Choisissez une vidéo.', 'Donnez un titre à la publication.'])
  assert.deepEqual(p.targets, ["L'heure choisie est déjà passée."])
  assert.equal(p.options.length, 1)
  assert.equal(needsOptions([yt], { 'youtube:2': defaults(yt) }), true)
  assert.equal(needsOptions([yt], { 'youtube:2': { ...defaults(yt), kids: 'no' } }), false)
  const at = new Date('2026-05-01T18:00:00')
  const items = [
    { kind: 'target', platform: 'youtube', account_id: 2, at: new Date('2026-05-01T18:40:00').toISOString(), title: 'A', status: 'scheduled' },
    { kind: 'target', platform: 'youtube', account_id: 2, at: new Date('2026-05-01T09:00:00').toISOString(), title: 'B', status: 'scheduled' },
    { kind: 'target', platform: 'youtube', account_id: 2, at: new Date('2026-05-02T18:10:00').toISOString(), title: 'C', status: 'scheduled' },
    { kind: 'target', platform: 'youtube', account_id: 3, at: new Date('2026-05-01T18:10:00').toISOString(), title: 'D', status: 'scheduled' },
  ]
  const near = nearbyPosts(items, [yt], () => at)
  assert.deepEqual(near['youtube:2'].map(x => [x.title, x.minutes]), [['B', 540], ['A', 40]])
  assert.deepEqual(tooClose(near), ['youtube:2'])
})

test('créneaux de 15 minutes, au moins 15 minutes après maintenant', () => {
  const at = (h: number, m: number, s = 0) => new Date(2026, 10, 25, h, m, s)
  const hm = (d: Date) => `${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')}`
  assert.equal(hm(earliestSlot(at(18, 7))), '25 18:30')
  assert.equal(hm(earliestSlot(at(18, 15))), '25 18:30')
  assert.equal(hm(earliestSlot(at(18, 15, 20))), '25 18:45')
  assert.equal(hm(earliestSlot(at(18, 0))), '25 18:15')
  assert.equal(hm(earliestSlot(at(23, 50))), '26 0:15')
  const today = daySlots(at(0, 0), at(22, 10))
  assert.deepEqual(today.map(hm), ['25 22:30', '25 22:45', '25 23:00', '25 23:15', '25 23:30', '25 23:45'])
  assert.equal(daySlots(new Date(2026, 10, 26), at(22, 10)).length, 96)
  assert.equal(hm(toSlot(at(9, 0), at(18, 7))), '25 18:30')
  assert.equal(hm(toSlot(new Date(2026, 10, 26, 9, 5), at(18, 7))), '26 9:15')
})

test('récapitulatif par compte et ordre des dates selon la langue', () => {
  const common = { title: 'Clair de lune', caption: 'Debussy #piano' }
  const tt = recapOf({ platform: 'tiktok' }, { ...(defaults({ platform: 'tiktok' }) as TikTokOpts), privacy: 'PUBLIC_TO_EVERYONE', comment: true, coverMs: 41500, aigc: true }, common,
    { privacyLabel: v => (v === 'PUBLIC_TO_EVERYONE' ? 'Tout le monde' : v), fmtMs: ms => `${ms / 1000} s` })
  assert.deepEqual(Object.fromEntries(tt), { Légende: 'Debussy #piano', Visibilité: 'Tout le monde', Autorisés: 'commentaires', Miniature: 'image à 41.5 s', 'Contenu IA': 'oui' })
  const ig = Object.fromEntries(recapOf({ platform: 'instagram' }, { text: '', feed: true, collaborators: '@a', coverMs: 2000 }, common, { coverImage: true }))
  assert.equal(ig.Couverture, 'image envoyée à part')
  assert.equal(ig.Collaborateurs, '@a')
  assert.equal(Object.fromEntries(recapOf({ platform: 'youtube' }, defaults({ platform: 'youtube' }), common))['Pour les enfants'], 'à indiquer')
  const ytRecap = (duration: number) => Object.fromEntries(recapOf({ platform: 'youtube' }, defaults({ platform: 'youtube' }), common,
    { coverImage: true, duration, config: { ...config, youtube_long_max_duration_sec: 43200 } })).Miniature
  assert.equal(ytRecap(600), 'image choisie')
  assert.equal(ytRecap(60), 'choisie par YouTube')
  assert.deepEqual(dateOrder('fr-FR'), ['day', 'month', 'year'])
  assert.deepEqual(dateOrder('en-US'), ['month', 'day', 'year'])
  assert.equal(fromParts({ day: 31, month: 2, year: 2027, hour: 10, minute: 0 }), null)
  assert.equal(fromParts({ day: 30, month: 11, year: 2026, hour: 19, minute: 10 })?.getHours(), 19)
})

test('filtre d’état : action requise, publié, non publié (par publication)', () => {
  const failed = target({ id: 2, status: 'FAILED', platform: 'instagram' })
  const ok = target({ id: 3, status: 'PUBLISHED', platform: 'youtube' })
  const later = target({ id: 4, post_id: 11, group: 'p11', status: 'SCHEDULED' })
  const draft = target({ id: 5, post_id: 12, group: 'p12', status: 'INBOX' })
  const routine = target({ id: 6, post_id: 13, group: 'p13', status: 'AWAITING_ROUTINE' })
  const v = video({ id: 9 })
  const all = [failed, ok, later, draft, routine, v]
  assert.ok(matchesStatus(draft, 'action') && !matchesStatus(draft, 'planned') && !matchesStatus(draft, 'done'))
  assert.ok(matchesStatus(routine, 'planned') && !matchesStatus(routine, 'action'))
  assert.ok(matchesStatus(v, 'done') && matchesStatus(ok, 'done'))
  assert.equal(filterByStatus(all, 'all'), all)
  // Publication p10 : un échec (Instagram) et une réussite (YouTube) → affichée entière dans « Action requise » et « Publié ».
  assert.deepEqual(filterByStatus(all, 'action').map(i => i.id), [2, 3, 5])
  assert.deepEqual(filterByStatus(all, 'done').map(i => i.id), [2, 3, 9])
  assert.deepEqual(filterByStatus(all, 'planned').map(i => i.id), [4, 6])
  // Choix multiple : non publié + échec ; aucun choix = tout.
  assert.deepEqual(filterByStatus(all, ['planned', 'failed']).map(i => i.id), [2, 3, 4, 6])
  assert.deepEqual(filterByStatus(all, ['inapp']).map(i => i.id), [5])
  assert.equal(filterByStatus(all, []), all)
  assert.deepEqual(parseStatusFilter('action'), ['failed', 'inapp'])
  assert.deepEqual(parseStatusFilter('planned,failed,x'), ['failed', 'planned'])
  assert.deepEqual(parseStatusFilter(null), [])
})

test('ligne simplement programmée : pas de texte « programmée » à droite', () => {
  const [g] = groupItems([target({ status: 'SCHEDULED' })])
  assert.equal(rowSide(g).text, '')
})

test('publier soi-même : lien par réseau et textes à copier', () => {
  assert.equal(linkOk('instagram', ''), true)
  assert.equal(linkOk('instagram', 'https://www.instagram.com/reel/DAbc12/'), true)
  assert.equal(linkOk('instagram', 'https://www.tiktok.com/@a/video/1'), false)
  assert.equal(linkOk('youtube', 'https://youtu.be/abcDEF12345'), true)
  assert.equal(linkOk('youtube', 'https://youtube.com/@chaine'), false)
  assert.equal(linkOk('tiktok', 'https://vm.tiktok.com/abc'), true)
  assert.deepEqual(manualTexts({ platform: 'youtube', options: { title: 'Nocturne', description: 'Au piano' } }, 'commun'),
    [['Titre YouTube', 'Nocturne'], ['Description', 'Au piano']])
  assert.deepEqual(manualTexts({ platform: 'instagram', options: { caption: 'Clair', hashtags: ['piano'] } }, ''), [['Légende', 'Clair\n\n#piano']])
  assert.deepEqual(manualTexts({ platform: 'tiktok', options: { title: 'Clair\n\n#piano', hashtags: ['piano'] } }, ''), [['Légende', 'Clair\n\n#piano']])
  assert.deepEqual(manualTexts({ platform: 'tiktok', options: {} }, 'Texte commun'), [['Légende', 'Texte commun']])
})

test('postReferences : valeurs non vides triées, rien sans références', () => {
  assert.deepEqual(postReferences({}), [])
  assert.deepEqual(postReferences({ references: { url_music: 'https://music.chapote.fr/s/a?c=1', vide: '  ', nul: null, a: 'x' } }),
    [['a', 'x'], ['url_music', 'https://music.chapote.fr/s/a?c=1']])
})

test('dayRows : les publications du jour, ou les résultats de la recherche par jour', () => {
  const morning = groupItems([target({ at: '2026-11-24T08:00:00Z', group: 'p1', post_id: 1 })])[0]
  const evening = groupItems([target({ at: '2026-11-24T18:00:00Z', group: 'p2', post_id: 2 })])[0]
  const kinds = (rows: ReturnType<typeof dayRows>) => rows.map(r => (r.type === 'head' ? `h${r.day}` : r.g.key))
  assert.deepEqual(kinds(dayRows({ groups: [morning, evening], search: null })), ['p1', 'p2'])
  assert.deepEqual(kinds(dayRows({ groups: [], search: null })), [])
  assert.deepEqual(kinds(dayRows({ groups: [morning], search: [{ day: '2026-11-24', groups: [morning, evening] }] })), ['h2026-11-24', 'p1', 'p2'])
  assert.deepEqual(kinds(dayRows({ groups: [morning], search: [] })), [])
})

test('dayCount : une carte par publication', () => {
  const g = groupItems([target()])
  assert.deepEqual(dayCount([], () => true), { n: 0, videos: true })
  assert.deepEqual(dayCount(g, () => true), { n: 1, videos: true })
  assert.deepEqual(dayCount(g, () => false), { n: 1, videos: false })
})

test('cible podcast : carte ordinaire du planning, avec son état, sur la ligne de sa publication', () => {
  const pod = target({ id: 2, platform: 'podcast', account_id: 7, account_name: 'Contes', status: 'FAILED', can_retry: true })
  const [g] = groupItems([target(), pod])
  assert.deepEqual(g.items.map(i => i.platform), ['tiktok', 'podcast'])
  assert.equal(stateOf(pod), 'failed')
  assert.equal(stateOf(target({ platform: 'podcast', status: 'PUBLISHED' })), 'done')
})

test('nature son : proposée avec une émission si le serveur l’annonce, acceptée par les émissions seules', () => {
  const pod = acc({ platform: 'podcast', id: 7, name: 'Contes' }), tt = acc({})
  const kinds: Config['post_kinds'] = { video: ['tiktok', 'podcast'], image: [], text: [], carousel: [], audio: ['podcast'] }
  assert.ok(offeredKinds({ post_kinds: kinds }, [tt, pod]).includes('audio'))
  assert.ok(!offeredKinds({ post_kinds: kinds }, [tt]).includes('audio'))
  // Serveur qui n'annonce pas la nature son : jamais proposée (il refuserait la publication).
  assert.ok(!offeredKinds({ post_kinds: { video: ['tiktok', 'podcast'] } }, [pod]).includes('audio'))
  assert.ok(!offeredKinds(null, [pod]).includes('audio'))
  assert.equal(kindProblem({ post_kinds: kinds }, 'audio', 'podcast'), null)
  assert.equal(kindProblem({ post_kinds: kinds }, 'audio', 'tiktok'), 'Son : podcast seulement')
  assert.equal(kindProblem({ post_kinds: kinds }, 'image', 'podcast'), 'Vidéo ou son seulement')
  const cfg = { ...config, post_kinds: kinds }
  const s = state({ kind: 'audio', hasVideo: false, chosen: [tt, pod], opts: { 'tiktok:1': defaults(tt), 'podcast:7': defaults(pod) } })
  const sp = stepProblems(s, cfg, now)
  assert.deepEqual(sp.content, ['Choisissez un son (MP3 ou M4A).'])
  assert.deepEqual(sp.targets, ['tt : son : podcast seulement.'])
  assert.ok(stepProblems(state({ kind: 'audio', size: 5000, chosen: [pod], opts: { 'podcast:7': defaults(pod) } }), cfg, now)
    .content.includes('Son trop volumineux (1000 o au plus).'))
  const ok = state({ kind: 'audio', size: 10, duration: null, chosen: [pod], opts: { 'podcast:7': defaults(pod) } })
  assert.deepEqual(stepProblems(ok, cfg, now), { content: [], targets: [], options: [] })
  const body = buildBody(null, { ...ok, caption: 'Légende' }, { kind: 'file', name: 'conte.mp3', size: 10 })
  assert.equal(body.kind, 'audio')
  assert.equal('file_name' in body ? body.file_name : null, 'conte.mp3')
  assert.deepEqual(body.targets.map(x => x.platform), ['podcast'])
})

test('vidéo : l’émission se coche à côté des réseaux et ses options partent avec sa cible', () => {
  const pod = acc({ platform: 'podcast', id: 7, name: 'Contes' }), tt = acc({})
  const kinds: Config['post_kinds'] = { video: ['tiktok', 'podcast'], audio: ['podcast'] }
  assert.equal(kindProblem({ post_kinds: kinds }, 'video', 'podcast'), null)
  const o: PodcastOpts = { ...(defaults(pod) as PodcastOpts), title: 'Épisode du lundi', episode: '4', season: '1', type: 'bonus', explicit: 'no' }
  const s = state({ chosen: [tt, pod], opts: { 'tiktok:1': defaults(tt), 'podcast:7': o } })
  const body = buildBody(null, { ...s, caption: 'Légende' }, { kind: 'file', name: 'v.mp4', size: 100 })
  assert.equal(body.kind, undefined)
  const target = body.targets.find(x => x.platform === 'podcast')
  assert.equal(target?.account_id, 7)
  assert.deepEqual(target?.options, { title: 'Épisode du lundi', episode_number: 4, season_number: 1, episode_type: 'bonus', explicit: false })
})

test('sondage, texte long, fil : proposés si le serveur les annonce pour un compte Threads', () => {
  const th = acc({ platform: 'threads', id: 4, name: 'th' }), fb = acc({ platform: 'facebook', id: 5, name: 'fb' })
  const kinds: Config['post_kinds'] = { video: ['tiktok', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'],
    carousel: ['threads'], poll: ['threads'], long_text: ['threads'], thread: ['threads'] }
  assert.deepEqual(offeredKinds({ post_kinds: kinds }, [th]), ['video', 'image', 'text', 'carousel', 'poll', 'long_text', 'thread'])
  assert.deepEqual(offeredKinds({ post_kinds: kinds }, [fb, acc({})]), ['video', 'image', 'text'])
  // Serveur qui ne les annonce pas : jamais proposées.
  assert.ok(!offeredKinds({ post_kinds: { ...kinds, poll: undefined } }, [th]).includes('poll'))
  assert.ok(!offeredKinds(null, [th]).includes('poll'))
  assert.equal(kindProblem({ post_kinds: kinds }, 'poll', 'threads'), null)
  assert.equal(kindProblem({ post_kinds: kinds }, 'poll', 'facebook'), 'Sondage : Threads seulement')
  assert.equal(kindProblem({ post_kinds: kinds }, 'long_text', 'facebook'), 'Texte long : Threads seulement')
  assert.equal(kindProblem({ post_kinds: kinds }, 'thread', 'tiktok'), 'Fil de posts : Threads seulement')
})

test('sondage, texte long, fil : problèmes, corps du POST, récapitulatif', () => {
  const th = acc({ platform: 'threads', id: 4, name: 'th' }), th2 = acc({ platform: 'threads', id: 6, name: 'th2' }), fb = acc({ platform: 'facebook', id: 5, name: 'fb' })
  const cfg: Config = { ...config, post_kinds: { video: ['threads', 'facebook'], text: ['threads', 'facebook'], poll: ['threads'], long_text: ['threads'], thread: ['threads'] } }
  // Texte propre et lien saisis plus tôt dans le panneau : ni l'un ni l'autre ne partent sur ces natures.
  const own = { ...(defaults(th) as ThreadsOpts), text: 'propre', link: 'https://e.fr', replyControl: 'mentioned_only' }
  const threads = { choices: [' Clair de lune ', 'Nocturne'], longText: ' Le texte long ', suites: [' Un ', 'Deux'] }
  const base = state({ kind: 'poll', hasVideo: true, size: null, duration: null, caption: 'Quel morceau ?', chosen: [th, th2],
    opts: { 'threads:4': own, 'threads:6': defaults(th2) }, threads })
  assert.deepEqual(stepProblems(base, cfg, now), { content: [], targets: [], options: [] })

  const poll = buildBody(null, { ...base, caption: 'Quel morceau ?' }, { kind: 'none' })
  assert.equal(poll.kind, 'poll')
  assert.equal('video_size' in poll ? poll.video_size : null, 0)
  assert.ok(!('file_name' in poll))
  assert.deepEqual(poll.targets.map(x => x.options), [
    { reply_control: 'mentioned_only', poll_choices: ['Clair de lune', 'Nocturne'] }, { poll_choices: ['Clair de lune', 'Nocturne'] },
  ])
  const long = buildBody(null, { ...base, kind: 'long_text', caption: 'Chronique' }, { kind: 'none' })
  assert.equal(long.kind, 'long_text')
  assert.deepEqual(long.targets[1].options, { long_text: 'Le texte long' })
  const thread = buildBody(null, { ...base, kind: 'thread', caption: 'Premier' }, { kind: 'none' })
  assert.deepEqual(thread.targets[1].options, { thread: ['Un', 'Deux'] })
  for (const b of [poll, long, thread]) for (const x of b.targets) { assert.ok(!('link' in x.options)); assert.ok(!('alt_text' in x.options)); assert.ok(!('text' in x.options)) }

  // Retour à la vidéo après un sondage : aucune option de sondage, de texte long ni de fil.
  const vid = buildBody(null, { ...base, kind: 'video', caption: 'Légende' }, { kind: 'file', name: 'v.mp4', size: 100 })
  for (const x of vid.targets) for (const k of ['poll_choices', 'long_text', 'thread']) assert.ok(!(k in x.options))
  assert.equal(buildTarget(th, own, { ...base, kind: 'text' }).options.text, 'propre')

  // Saisie incomplète : messages bloquants à l'étape du contenu ; compte Facebook refusé avec sa raison.
  const bad = stepProblems({ ...base, caption: '', threads: { ...threads, choices: ['a'] }, chosen: [th, fb], opts: { ...base.opts, 'facebook:5': defaults(fb) } }, cfg, now)
  assert.deepEqual(bad.content, ['Un sondage compte de 2 à 4 choix.', 'Écrivez la question du sondage.'])
  assert.deepEqual(bad.targets, ['fb : sondage : Threads seulement.'])
  const enNum = (n: number) => new Intl.NumberFormat('en-US').format(n)
  assert.ok(problems({ ...base, kind: 'long_text', caption: 'Titre', threads: { ...threads, longText: 'x'.repeat(10_001) } }, cfg, now, undefined, undefined, enNum)
    .includes('Texte long trop long (10,000 caractères au plus, un emoji compte pour plusieurs).'))

  const rows = recapOf(th, own, { title: 'T', caption: 'Quel morceau ?' }, { kind: 'poll', threads, config: cfg })
  assert.deepEqual(rows[0], ['Nature', 'Sondage'])
  assert.deepEqual(rows[1], ['Question', 'Quel morceau ?'])
  assert.deepEqual(rows.at(-1), ['Choix du sondage', '1. Clair de lune · 2. Nocturne'])
  assert.ok(!rows.some(([k]) => k === 'Lien'))
  assert.deepEqual(recapOf(fb, defaults(fb), { title: 'T', caption: 'x' }, { kind: 'text', threads }).some(([k]) => k === 'Nature'), false)
  const longRows = recapOf(th, own, { title: 'T', caption: 'Titre' }, { kind: 'long_text', threads: { ...threads, longText: 'x'.repeat(1234) }, config: cfg, fmtNumber: enNum })
  assert.deepEqual(longRows.at(-1), ['Longueur du texte long', '1,234 / 10,000'])
})
