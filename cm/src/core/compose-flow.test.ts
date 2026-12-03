// FICHIER COPIÉ depuis shared/cm-core/compose-flow.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Parcours de la Nouvelle publication : problèmes par étape (ordre du site), étape des réglages, espace, comptes
// indisponibles, corps de POST /api/cm/posts, jour d'arrivée, brouillon de l'assistant. Cas du site
// (pages/Composer.tsx) et de l'app (mobile meta.test.ts, planning.test.ts), réunis ici.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  accountProblems, accountRecap, applyCommonAll, applyProposalOptions, buildBody, buildTarget, commonFromProposal, creatorInfoNeeded, forgetCovers,
  groupAccounts, initialOpts, landingDay, needSettings, postOrg, requiresKids, stepProblems, unavailable, uploadSize,
  type ComposeState, type FlowDeps, type FlowIssue,
} from './compose-flow.ts'
import { slotIssue } from './compose-dates.ts'
import { COMPOSER_RULES, type FacebookOpts, type InstaOpts, type ThreadsOpts, type TikTokOpts, type YouTubeOpts } from './composer.ts'
import { fill } from './i18n.ts'

const config = { max_upload_bytes: 1000, youtube_max_duration_sec: 180, instagram_max_duration_sec: 900, threads_text_max: 500,
  threads_max_duration_sec: 300, threads_image_max_bytes: 8000, threads_carousel_max: 20, facebook_description_max: 5000,
  facebook_reel_max_sec: 90, facebook_image_max_bytes: 10000,
  post_kinds: { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'], carousel: ['threads'] } } as never
const now = new Date('2026-11-24T10:00:00Z').getTime()
const say = (i: FlowIssue) => ('account' in i && i.account ? `${i.account} : ${i.code}` : i.code)
const deps: FlowDeps = { t: fill, fmtSize: b => `${b} o`, fmtDuration: s => `${s} s`, timeIssue: d => slotIssue(d, now), say }
const acc = (platform: string, id: number, name: string | null, o: Record<string, unknown> = {}) =>
  ({ platform, id, name, can_publish: true, needs_reconnect: false, mode: 'api', ...o }) as never as ComposeState['chosen'][number] & { platform: 'tiktok' }
const tt = acc('tiktok', 1, 'tt'), yt = acc('youtube', 2, 'yt'), ig = acc('instagram', 3, 'ig'), th = acc('threads', 4, 'th'), fb = acc('facebook', 5, 'fb')
const D = (p: string) => COMPOSER_RULES[p as 'tiktok'].defaults({})
const state = (o: Partial<ComposeState> = {}): ComposeState => ({
  hasVideo: true, size: 100, duration: 30, title: 'T', chosen: [], opts: {}, creators: {}, when: 'at',
  at: new Date('2026-12-01T10:00:00Z'), sameTime: true, times: {}, kids: 'no', ...o,
})
const ci = { can_post: true, creator: { max_video_post_duration_sec: 20, privacy_level_options: [] } } as never

test('étape 1 : contenu (ordre du site), taille envoyée pour toutes les natures', () => {
  assert.deepEqual(stepProblems(state({ hasVideo: false, title: ' ' }), config, deps).content, ['Choisissez une vidéo.', 'Donnez un titre à la publication.'])
  assert.deepEqual(stepProblems(state({ size: 5000 }), config, deps).content, ['Vidéo trop volumineuse (1000 o au plus).'])
  assert.deepEqual(stepProblems(state({ kind: 'image', image: null }), config, deps).content, ['Choisissez une image.'])
  assert.deepEqual(stepProblems(state({ kind: 'carousel', items: [{ name: 'a.jpg', size: 1 }] }), config, deps).content,
    ['Un carrousel compte de 2 à 20 images ou vidéos.'])
  assert.deepEqual(stepProblems(state({ kind: 'carousel', items: [{ name: 'a.jpg', size: 1 }, { name: 'b.mp4', size: 2 }] }), config, deps).content, [])
  assert.deepEqual(stepProblems(state({ kind: 'text', hasVideo: false }), config, deps).content, [])
  // Divergence : l'app ne vérifiait la taille que pour une vidéo ; le serveur la refuse pour tout (carrousel : la somme).
  assert.deepEqual(stepProblems(state({ kind: 'image', image: { name: 'a.png', size: 1500 } }), config, deps).content, ['Image trop volumineuse (1000 o au plus).'])
  assert.deepEqual(stepProblems(state({ kind: 'carousel', items: [{ name: 'a.jpg', size: 600 }, { name: 'b.mp4', size: 600 }] }), config, deps).content,
    ['Carrousel trop volumineux (1000 o au plus).'])
  assert.equal(uploadSize({ kind: 'text', size: 99 }), 0)
  assert.equal(uploadSize({ size: null }), 0)
})

test('étape 2 : comptes, propriétaires, heures (codes dits par chaque projet), limite d’âge', () => {
  assert.deepEqual(stepProblems(state(), config, deps).targets, ['Choisissez au moins un compte.'])
  // Comptes de plusieurs propriétaires (l'app le permet à la sélection ; le site le bloque avant).
  const a = acc('instagram', 3, 'ig', { org_id: 1 }), b = acc('tiktok', 1, 'tt', { org_id: 2 })
  assert.deepEqual(stepProblems(state({ chosen: [a, b], opts: { 'instagram:3': D('instagram'), 'tiktok:1': D('tiktok') } }), config, deps).targets,
    ['Choisissez des comptes d’un même propriétaire (une publication par propriétaire).'])
  assert.deepEqual(stepProblems(state({ chosen: [ig], opts: { 'instagram:3': D('instagram') }, at: new Date(now - 3600e3) }), config, deps).targets, ['time_past'])
  assert.deepEqual(stepProblems(state({ chosen: [ig], opts: { 'instagram:3': D('instagram') }, at: new Date(now + 5 * 60e3) }), config, deps).targets, ['time_too_close'])
  assert.deepEqual(stepProblems(state({ chosen: [ig], opts: { 'instagram:3': D('instagram') }, sameTime: false, times: { 'instagram:3': new Date(now) } }), config, deps).targets,
    ['ig : time_too_close'])
  // Nature refusée : à retirer dès l'étape des comptes (nom du compte, sinon de sa plateforme).
  const nameless = acc('tiktok', 9, null)
  assert.deepEqual(stepProblems(state({ kind: 'text', chosen: [nameless, th], opts: { 'tiktok:9': D('tiktok'), 'threads:4': D('threads') } }), config, deps).targets,
    ['TikTok : Pas de « Texte » sur TikTok'])
  assert.deepEqual(stepProblems(state({ chosen: [yt], opts: { 'youtube:2': D('youtube') }, kids: '' }), config, deps).targets, ['kids_missing'])
  // Autre nature qu'une vidéo : seule la nature refusée est dite (l'app ne montre la limite d'âge qu'aux vidéos).
  assert.ok(!stepProblems(state({ kind: 'text', chosen: [yt], opts: { 'youtube:2': D('youtube') }, kids: '' }), config, deps).targets.includes('kids_missing'))
  assert.equal(requiresKids([tt, yt]), true)
  assert.equal(requiresKids([tt]), false)
})

test('étape 3 : réglages de chaque compte', () => {
  const s = state({ size: 100, duration: 200, chosen: [tt, yt, ig], creators: { 'tiktok:1': ci },
    opts: { 'tiktok:1': D('tiktok'), 'youtube:2': D('youtube'), 'instagram:3': { ...D('instagram'), collaborators: 'a b c d' } as InstaOpts } })
  assert.deepEqual(stepProblems(s, config, deps).options, [
    'tt : vidéo trop longue (20 s au plus sur ce compte).', 'tt : choisissez qui peut voir la vidéo.',
    'yt : indiquez si la vidéo est conçue pour les enfants.', 'yt : vidéo trop longue pour un Short (3 min au plus).',
    'ig : 3 collaborateurs au plus.',
  ])
  // Image : la limite de chaque réseau, sur la taille de l'image.
  const img = state({ kind: 'image', image: { name: 'a.png', size: 9000 }, chosen: [th, fb], opts: { 'threads:4': D('threads'), 'facebook:5': D('facebook') } })
  assert.deepEqual(accountProblems(th, img, config, deps), ['image trop lourde (8000 o au plus sur Threads).'])
  assert.deepEqual(accountProblems(fb, img, config, deps), [])
  assert.deepEqual(accountProblems(tt, state({ kind: 'text', opts: { 'tiktok:1': D('tiktok') } }), config, deps), ['Pas de « Texte » sur TikTok'])
  assert.deepEqual(accountProblems(ig, state(), config, deps), [])
})

test('étape des réglages : choix à faire à la main ou problème à régler (union du site et de l’app)', () => {
  const none = () => []
  assert.equal(needSettings([yt], { 'youtube:2': D('youtube') }, none), true)
  assert.equal(needSettings([yt], { 'youtube:2': { ...D('youtube'), kids: 'no' } as YouTubeOpts }, none), false)
  assert.equal(needSettings([tt], { 'tiktok:1': D('tiktok') }, none), true)
  assert.equal(needSettings([tt], { 'tiktok:1': { ...D('tiktok'), mode: 'draft' } as TikTokOpts }, none), false)
  assert.equal(needSettings([ig], { 'instagram:3': D('instagram') }, none), false)
  assert.equal(needSettings([ig], { 'instagram:3': D('instagram') }, () => ['x']), true)
})

test('espace de la publication, comptes indisponibles (ordre du site), groupes', () => {
  assert.deepEqual(postOrg([{ org_id: 12 }, { org_id: 12 }], null), { org: 12, mixed: false })
  assert.deepEqual(postOrg([{ org_id: null }], 5), { org: null, mixed: false })
  assert.equal(postOrg([{ org_id: 12 }, { org_id: null }], null).mixed, true)
  assert.deepEqual(postOrg([], 7), { org: 7, mixed: false })
  assert.equal(unavailable({ can_publish: true, needs_reconnect: false, role: 'viewer' }), 'Lecture seule')
  assert.equal(unavailable({ can_publish: true, needs_reconnect: false, role: 'editor' }), null)
  // Divergence : l'app disait « Lecture seule » avant « Indisponible » ; le site d'abord l'indisponibilité.
  assert.equal(unavailable({ can_publish: false, needs_reconnect: true, role: 'viewer' }), 'Indisponible : à reconnecter')
  assert.equal(unavailable({ can_publish: false, needs_reconnect: false }), 'Indisponible')
  assert.deepEqual(groupAccounts({ accounts: [{ platform: 'tiktok', id: 1 }] }, [tt, yt]), [tt])
})

test('corps envoyé : cibles, heures, nature, droits, brouillon', () => {
  assert.equal(buildTarget(ig, D('instagram'), state({ when: 'now' })).scheduled_at, null)
  const own = new Date('2026-12-02T08:00:00Z')
  assert.equal(buildTarget(ig, D('instagram'), state({ sameTime: false, times: { 'instagram:3': own } })).scheduled_at, own.toISOString())
  assert.equal(buildTarget(ig, D('instagram'), state({ sameTime: false })).scheduled_at, '2026-12-01T10:00:00.000Z')
  // Divergence : image de couverture à part seulement pour une vidéo (le site l'appliquait à toutes les natures).
  const cover = { ...D('instagram'), coverMs: 2000 } as InstaOpts
  assert.equal('thumb_offset_ms' in buildTarget(ig, cover, state({ coverImage: true })).options, false)
  assert.equal(buildTarget(ig, cover, state({ coverImage: true, kind: 'image' })).options.thumb_offset_ms, 2000)
  const body = buildBody(7, { ...state({ chosen: [ig] }), caption: 'c', title: ' T ' }, { kind: 'file', name: 'v.mp4', size: 99 })
  assert.deepEqual({ ...body, targets: undefined }, { org_id: 7, title: 'T', caption: 'c', targets: undefined, file_name: 'v.mp4', video_size: 99 })
  // Divergence : le site envoyait kind « video » pour une vidéo du téléphone ; plus jamais (serveur plus ancien compris).
  assert.equal('kind' in body, false)
  const fromAsset = buildBody(null, { ...state({ chosen: [ig] }), caption: '' }, { kind: 'asset', id: 4 })
  assert.equal(fromAsset.asset_id, 4); assert.equal(fromAsset.file_name, undefined); assert.equal('rights' in fromAsset, false)
  // Droits : seulement s'ils sont précisés, note sans espaces et seulement si elle n'est pas vide (toutes natures).
  const r = buildBody(null, { ...state({ chosen: [ig] }), caption: '', rights: 'protected', rightsNote: '  reprise  ' }, { kind: 'asset', id: 4 })
  assert.equal(r.rights, 'protected'); assert.equal(r.rights_note, 'reprise')
  assert.equal('rights_note' in buildBody(null, { ...state(), caption: '', rights: 'unknown', rightsNote: '  ' }, { kind: 'asset', id: 4 }), false)
  assert.equal('rights' in buildBody(null, { ...state(), caption: '', rights: '', rightsNote: 'x' }, { kind: 'asset', id: 4 }), false)
  const txt = buildBody(null, { ...state({ chosen: [th], kind: 'text' }), caption: 'c', rights: 'public_domain' }, { kind: 'none' }, { draft: true })
  assert.deepEqual({ ...txt, targets: undefined }, { org_id: null, title: 'T', caption: 'c', rights: 'public_domain', kind: 'text', draft: true, targets: undefined, video_size: 0 })
  const img = buildBody(null, { ...state({ kind: 'image' }), caption: '' }, { kind: 'file', name: 'a.png', size: 5 })
  assert.equal(img.kind, 'image'); assert.equal(img.file_name, 'a.png'); assert.equal(img.video_size, 5)
  const car = buildBody(null, { ...state({ kind: 'carousel' }), caption: '' }, { kind: 'items', items: [{ name: 'a.jpg', size: 1 }, { name: 'b.mp4', size: 2 }] })
  assert.deepEqual(car.items, [{ file_name: 'a.jpg', size: 1 }, { file_name: 'b.mp4', size: 2 }])
  // Compte sans réglages : ceux de départ.
  assert.deepEqual(buildBody(null, { ...state({ chosen: [th] }), caption: '' }, { kind: 'none' }).targets[0].options, {})
  assert.equal('draft' in buildBody(null, { ...state(), caption: '' }, { kind: 'none' }), false)
})

test('jour à montrer après l’envoi', () => {
  assert.equal(landingDay({ when: 'now', at: new Date(), sameTime: true, times: {}, chosen: [] }, new Date(2026, 4, 3, 12)), '2026-05-03')
  assert.equal(landingDay({ when: 'at', at: new Date(2026, 4, 9, 12), sameTime: true, times: {}, chosen: [] }), '2026-05-09')
  assert.equal(landingDay({ when: 'at', at: new Date(2026, 4, 9, 12), sameTime: false, times: { 'instagram:3': new Date(2026, 4, 7, 8) }, chosen: [ig, tt] }), '2026-05-07')
})

test('réglages de départ, communs de l’étape 1, autre vidéo', () => {
  assert.equal((initialOpts(tt, { kids: '', ai: true }) as TikTokOpts).aigc, true)
  assert.deepEqual(initialOpts(yt, { kids: 'yes', ai: true }), { ...D('youtube'), kids: 'yes', synthetic: true })
  assert.deepEqual(initialOpts(ig, { kids: 'yes', ai: true }), D('instagram'))
  const opts = { 'youtube:2': D('youtube'), 'instagram:3': { ...D('instagram'), coverMs: 5 } as InstaOpts, 'threads:4': D('threads') }
  const common = applyCommonAll(opts, { kids: 'no', ai: true })
  assert.equal((common['youtube:2'] as YouTubeOpts).kids, 'no')
  assert.equal(common['threads:4'], opts['threads:4'])
  const forgot = forgetCovers(opts)
  assert.equal((forgot['instagram:3'] as InstaOpts).coverMs, null)
  assert.equal(forgot['threads:4'], opts['threads:4'])
  assert.equal(creatorInfoNeeded(tt), true)
  assert.equal(creatorInfoNeeded(ig), false)
})

test('brouillon de l’assistant : limite d’âge, contenu IA seulement si une option le dit, réglages par compte', () => {
  assert.deepEqual(commonFromProposal({ 'youtube:2': { made_for_kids: false, synthetic_media: false }, 'tiktok:1': { is_aigc: false } }), { kids: 'no' })
  // Divergence : l'app prenait la première valeur trouvée (false pouvait l'emporter sur un true plus loin).
  assert.deepEqual(commonFromProposal({ 'tiktok:1': { is_aigc: false }, 'youtube:2': { synthetic_media: true } }), { ai: true })
  assert.deepEqual(commonFromProposal(null), {})
  const cur = { 'threads:4': D('threads'), 'facebook:5': D('facebook') }
  const next = applyProposalOptions(cur, { 'threads:4': { text: 'Salut' }, 'facebook:5': { caption: 'C' }, 'tiktok:1': { caption: 'x' } })
  assert.equal((next['threads:4'] as ThreadsOpts).text, 'Salut')
  assert.equal((next['facebook:5'] as FacebookOpts).description, 'C')
  assert.equal('tiktok:1' in next, false)
})

test('récapitulatif d’un compte : couverture à part seulement pour une vidéo', () => {
  const s = state({ coverImage: true, opts: { 'instagram:3': D('instagram') } })
  assert.equal(Object.fromEntries(accountRecap(ig, s, config, fill)).Couverture, 'image envoyée à part')
  assert.deepEqual(accountRecap(tt, s, config, fill), [])
})
