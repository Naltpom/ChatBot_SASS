// FICHIER COPIÉ depuis shared/cm-core/composer.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
// Règles par réseau de la Nouvelle publication : réglages de départ, options de l'API dans les deux sens (une
// vérification du corps envoyé par divergence tranchée entre le site et l'app), problèmes, récapitulatif, règles
// des panneaux TikTok. Cas du site (cm/src/composer/*.tsx) et de l'app (mobile meta.test.ts, planning.test.ts).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  COMPOSER_RULES, THREADS_REPLY_CONTROLS, THREADS_REPLY_LABEL, composerRules, optionsFromApi, optionsToApi, parseCollaborators, threadsText,
  tiktokBadge, tiktokBranded, tiktokPatch, tiktokPrivacyAllowed, trialMax, type FacebookOpts, type InstaOpts, type ProblemCtx, type ThreadsOpts,
  type TikTokOpts, type YouTubeOpts,
} from './composer.ts'
import { fill } from './i18n.ts'

const tr = fill
const config = { max_upload_bytes: 1000, youtube_max_duration_sec: 180, instagram_max_duration_sec: 900, threads_text_max: 500,
  threads_max_duration_sec: 300, threads_image_max_bytes: 8000, threads_carousel_max: 20, facebook_description_max: 50,
  facebook_reel_max_sec: 90, facebook_image_max_bytes: 10000 } as never
const ctx = (o: Partial<ProblemCtx> = {}): ProblemCtx => ({ kind: 'video', caption: '', title: 'T', size: null, duration: 30, config,
  fmtDuration: s => `${s} s`, fmtSize: b => `${b} o`, ...o })
const R = COMPOSER_RULES
const tiktok = (o: Partial<TikTokOpts> = {}): TikTokOpts => ({ ...(R.tiktok.defaults({}) as TikTokOpts), ...o })
const youtube = (o: Partial<YouTubeOpts> = {}): YouTubeOpts => ({ ...(R.youtube.defaults({}) as YouTubeOpts), ...o })
const insta = (o: Partial<InstaOpts> = {}): InstaOpts => ({ ...(R.instagram.defaults({}) as InstaOpts), ...o })
const threads = (o: Partial<ThreadsOpts> = {}): ThreadsOpts => ({ ...(R.threads.defaults({}) as ThreadsOpts), ...o })
const facebook = (o: Partial<FacebookOpts> = {}): FacebookOpts => ({ ...(R.facebook.defaults({}) as FacebookOpts), ...o })
const video = { kind: 'video' as const }

test('réglages de départ', () => {
  assert.equal(tiktok().mode, 'direct')
  assert.equal((R.tiktok.defaults({ can_direct: false }) as TikTokOpts).mode, 'draft')
  assert.deepEqual(R.threads.defaults({}), { text: '', reply: 'everyone', topic: '', link: '', alt: '', igStory: false })
  assert.deepEqual(R.facebook.defaults({}), { description: '', title: '', format: 'auto', link: '' })
  assert.deepEqual(R.instagram.defaults({}), { text: '', feed: true, collaborators: '' })
  // Plateforme inconnue (serveur plus récent) : les règles d'Instagram.
  assert.equal(composerRules('myspace'), R.instagram)
})

test('TikTok : corps envoyé, miniature arrondie', () => {
  const t = tiktok({ privacy: 'SELF_ONLY', commercial: true, yourBrand: true, text: 'à moi' })
  assert.deepEqual(R.tiktok.toApi(t, video), { mode: 'direct', privacy_level: 'SELF_ONLY', allow_comment: false, allow_duet: false,
    allow_stitch: false, brand_organic: true, brand_content: false, title: 'à moi' })
  assert.equal(R.tiktok.toApi({ ...t, mode: 'draft' }, video).privacy_level, null)
  // Divergence : le site envoyait la miniature telle quelle ; l'API attend des millisecondes entières.
  assert.equal(R.tiktok.toApi({ ...t, coverMs: 41500.4 }, video).cover_timestamp_ms, 41500)
  assert.equal('cover_timestamp_ms' in R.tiktok.toApi({ ...t, mode: 'draft', coverMs: 1000 }, video), false)
  assert.equal(R.tiktok.toApi({ ...t, aigc: true }, video).is_aigc, true)
  assert.deepEqual(R.tiktok.fromApi({ mode: 'draft', privacy_level: 'FRIENDS', caption: 'c', cover_timestamp_ms: 5, is_aigc: true }, tiktok()),
    { ...tiktok(), mode: 'draft', privacy: 'FRIENDS', text: 'c', coverMs: 5, aigc: true })
})

test('TikTok : problèmes, réglages obligatoires, parcours', () => {
  const ci = { can_post: true, creator: { max_video_post_duration_sec: 20, privacy_level_options: [] } } as never
  assert.deepEqual(R.tiktok.problems(tiktok(), ctx({ creator: 'loading' }), tr), ['options du compte en cours de lecture…'])
  assert.deepEqual(R.tiktok.problems(tiktok(), ctx(), tr), ['options du compte TikTok illisibles.'])
  assert.deepEqual(R.tiktok.problems(tiktok(), ctx({ creator: { can_post: false, creator: null } }), tr), ['publication impossible sur ce compte.'])
  assert.deepEqual(R.tiktok.problems(tiktok(), ctx({ creator: ci }), tr), ['vidéo trop longue (20 s au plus sur ce compte).', 'choisissez qui peut voir la vidéo.'])
  assert.deepEqual(R.tiktok.problems(tiktok({ privacy: 'PUBLIC_TO_EVERYONE', commercial: true }), ctx({ creator: ci, duration: 10 }), tr),
    ["indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux."])
  assert.equal(R.tiktok.needsSettings!(tiktok()), true)
  assert.equal(R.tiktok.needsSettings!(tiktok({ mode: 'draft' })), false)
  assert.equal(R.tiktok.journeyProblem!(tiktok(), undefined), 'reading')
  assert.equal(R.tiktok.journeyProblem!(tiktok(), { error: 'x' }), 'cannot_post')
  assert.equal(R.tiktok.journeyProblem!(tiktok(), ci), 'privacy')
  assert.equal(R.tiktok.journeyProblem!(tiktok({ privacy: 'FRIENDS' }), ci), null)
})

test('TikTok : règles des panneaux (Content Sharing Guidelines)', () => {
  const o = tiktok({ privacy: 'SELF_ONLY', commercial: true, yourBrand: true })
  assert.deepEqual(tiktokPatch(o, { commercial: false }), { commercial: false, yourBrand: false, branded: false })
  assert.deepEqual(tiktokPatch(o, { branded: true }), { branded: true, privacy: '' })
  assert.deepEqual(tiktokPatch({ ...o, privacy: 'FRIENDS' }, { branded: true }), { branded: true })
  assert.equal(tiktokPrivacyAllowed({ ...o, branded: true }, 'SELF_ONLY'), false)
  assert.equal(tiktokPrivacyAllowed(o, 'SELF_ONLY'), true)
  assert.equal(tiktokBranded({ ...o, branded: true }), true)
  assert.equal(tiktokBranded({ ...o, branded: true, mode: 'draft' }), false)
  assert.equal(tiktokBadge({ ...o, branded: true }), 'Votre vidéo sera étiquetée « Partenariat rémunéré ».')
  assert.equal(tiktokBadge(o), 'Votre vidéo sera étiquetée « Contenu promotionnel ».')
  assert.equal(tiktokBadge(tiktok({ commercial: true })), null)
})

test('YouTube : corps envoyé, limite d’âge, réglages obligatoires', () => {
  assert.deepEqual(R.youtube.toApi(youtube({ kids: 'no', tags: 'a, b,,c ' }), video), { tags: ['a', 'b', 'c'], privacy_status: 'public',
    made_for_kids: false, synthetic_media: false, category_id: '10', notify_subscribers: true })
  assert.equal(R.youtube.kidsFromApi!({ made_for_kids: true }), 'yes')
  assert.equal(R.youtube.kidsFromApi!({}), undefined)
  assert.deepEqual(R.youtube.applyCommon!(youtube(), { kids: 'no', ai: true }), youtube({ kids: 'no', synthetic: true }))
  // Divergence : l'app demandait les réglages tant que la limite d'âge n'est pas dite, le site non. Union des deux.
  assert.equal(R.youtube.needsSettings!(youtube()), true)
  assert.equal(R.youtube.needsSettings!(youtube({ kids: 'yes' })), false)
  assert.deepEqual(R.youtube.problems(youtube(), ctx({ duration: 200 }), tr),
    ['indiquez si la vidéo est conçue pour les enfants.', 'vidéo trop longue pour un Short (3 min au plus).'])
})

test('Instagram : collaborateurs, couverture arrondie, image envoyée à part', () => {
  assert.deepEqual(parseCollaborators('@a, b  a;c'), ['a', 'b', 'c'])
  assert.deepEqual(parseCollaborators(undefined), [])
  // Divergence : collaborateurs (option de l'app) envoyés aussi par le site ; trois au plus.
  assert.deepEqual(R.instagram.toApi(insta({ feed: false, collaborators: '@x, y' }), video), { share_to_feed: false, collaborators: ['x', 'y'] })
  assert.deepEqual(R.instagram.toApi(insta(), video), { share_to_feed: true })
  assert.deepEqual(R.instagram.problems(insta({ collaborators: 'a b c d' }), ctx(), tr), ['3 collaborateurs au plus.'])
  assert.deepEqual(R.instagram.problems(insta(), ctx({ duration: 2 }), tr), ['un Reel dure de 3 s à 15 min.'])
  // Divergence : miniature arrondie (le site l'envoyait telle quelle).
  assert.equal(R.instagram.toApi(insta({ coverMs: 2000.6 }), video).thumb_offset_ms, 2001)
  assert.equal('thumb_offset_ms' in R.instagram.toApi(insta({ coverMs: 2000 }), { kind: 'video', coverImage: true }), false)
  assert.equal(R.instagram.toApi(insta({ trial: 'manual' }), video).trial, 'manual')
  assert.equal(trialMax(null), 3)
  assert.equal(trialMax({ features: { ig_trials_unlimited: true } } as never), 10)
})

test('Threads : noms du site, « tout le monde » non envoyé, texte alternatif', () => {
  const th = threads({ text: 'Bonjour', reply: 'mentioned_only', topic: '#piano', link: 'https://x.fr', alt: ' Un piano ' })
  assert.deepEqual(R.threads.toApi(th, video), { text: 'Bonjour', reply_control: 'mentioned_only', topic_tag: 'piano' })
  assert.equal(R.threads.toApi(th, { kind: 'text' }).link, 'https://x.fr')
  // Divergence : le site envoyait reply_control « everyone » (valeur par défaut de l'API) ; plus maintenant.
  assert.deepEqual(R.threads.toApi(threads(), video), {})
  // Divergence : l'app n'envoyait pas le texte alternatif (image, carrousel).
  assert.equal(R.threads.toApi(th, { kind: 'image' }).alt_text, 'Un piano')
  assert.equal(R.threads.toApi(th, { kind: 'carousel' }).alt_text, 'Un piano')
  assert.equal('alt_text' in R.threads.toApi(th, { kind: 'text' }), false)
  assert.equal(R.threads.toApi(threads({ igStory: true }), video).crossreshare_to_ig, true)
  // Divergence : l'app ne reprenait ni la légende de l'assistant ni le texte alternatif, et ne vérifiait pas « qui
  // peut répondre ».
  assert.deepEqual(optionsFromApi('threads:1', { caption: 'Salut', reply_control: 'followers_only', topic_tag: 'piano', alt_text: 'A', crossreshare_to_ig: true }, threads()),
    threads({ text: 'Salut', reply: 'followers_only', topic: 'piano', alt: 'A', igStory: true }))
  assert.equal((optionsFromApi('threads:1', { reply_control: 'bizarre' }, threads()) as ThreadsOpts).reply, 'everyone')
  assert.deepEqual(THREADS_REPLY_CONTROLS, ['everyone', 'followers_only', 'accounts_you_follow', 'mentioned_only', 'parent_post_author_only'])
  assert.equal(THREADS_REPLY_LABEL.parent_post_author_only, 'Personne (vous seul)')
  assert.equal(threadsText(threads(), '', 'Titre'), 'Titre')
})

test('Threads : problèmes (phrases du site, liens comptés comme l’API)', () => {
  assert.deepEqual(R.threads.problems(threads(), ctx({ caption: 'x'.repeat(501) }), tr),
    ['texte trop long (500 caractères au plus, un emoji compte pour plusieurs).'])
  assert.deepEqual(R.threads.problems(threads({ text: 'court' }), ctx({ caption: 'x'.repeat(501) }), tr), [])
  const links = (n: number) => Array.from({ length: n }, (_, i) => `https://a.fr/${i}`).join(' ')
  assert.deepEqual(R.threads.problems(threads({ text: links(5) }), ctx(), tr), [])
  assert.deepEqual(R.threads.problems(threads({ text: `${links(5)} https://a.fr/0` }), ctx(), tr), [])        // doublon : un seul lien
  assert.deepEqual(R.threads.problems(threads({ text: links(6) }), ctx(), tr), ['5 liens au plus par publication.'])
  assert.deepEqual(R.threads.problems(threads({ text: links(5), link: 'https://b.fr' }), ctx({ kind: 'text' }), tr), ['5 liens au plus par publication.'])
  assert.deepEqual(R.threads.problems(threads({ topic: 'a.b' }), ctx(), tr), ['sujet invalide (50 caractères au plus, sans point ni « & »).'])
  assert.deepEqual(R.threads.problems(threads({ link: 'chapote.fr' }), ctx({ kind: 'text' }), tr), ['lien invalide (adresse complète, commençant par https://).'])
  assert.deepEqual(R.threads.problems(threads(), ctx({ duration: 400 }), tr), ['vidéo trop longue (300 s au plus sur Threads).'])
  assert.deepEqual(R.threads.problems(threads(), ctx({ kind: 'image', size: 9000 }), tr), ['image trop lourde (8000 o au plus sur Threads).'])
})

test('Facebook : « auto » non envoyé, légende de l’assistant, longueur comme l’API', () => {
  const fb = facebook({ description: 'Desc', title: 'Titre', format: 'video', link: 'https://x.fr' })
  assert.deepEqual(R.facebook.toApi(fb, video), { description: 'Desc', format: 'video', title: 'Titre' })
  assert.deepEqual(R.facebook.toApi(fb, { kind: 'text' }), { description: 'Desc', link: 'https://x.fr' })
  // Divergence : le site envoyait format « auto » (valeur par défaut de l'API) ; plus maintenant.
  assert.deepEqual(R.facebook.toApi(facebook({ description: 'D' }), video), { description: 'D' })
  // Divergence : l'app ne reprenait pas la légende de l'assistant.
  assert.equal((optionsFromApi('facebook:2', { caption: 'Légende' }, facebook()) as FacebookOpts).description, 'Légende')
  assert.equal((optionsFromApi('facebook:2', { format: 'bizarre' }, facebook()) as FacebookOpts).format, 'auto')
  assert.equal((optionsFromApi('facebook:2', { format: 'reel' }, facebook()) as FacebookOpts).format, 'reel')
  // Divergence : longueur comptée comme facebook.py (len du texte tel quel : espaces compris, un emoji = 1).
  assert.deepEqual(R.facebook.problems(facebook({ description: `${'x'.repeat(48)}  ` }), ctx(), tr), [])
  assert.deepEqual(R.facebook.problems(facebook({ description: `${'x'.repeat(49)}  ` }), ctx(), tr), ['texte trop long (50 caractères au plus).'])
  assert.deepEqual(R.facebook.problems(facebook({ description: '🎹'.repeat(50) }), ctx(), tr), [])
  assert.deepEqual(R.facebook.problems(facebook(), ctx({ kind: 'text' }), tr), ['écrivez un texte ou donnez un lien.'])
  assert.deepEqual(R.facebook.problems(facebook({ link: 'https://chapote.fr' }), ctx({ kind: 'text' }), tr), [])
  assert.deepEqual(R.facebook.problems(facebook({ link: 'chapote.fr' }), ctx({ kind: 'text' }), tr), ['lien invalide (adresse complète, commençant par https://).'])
  // Divergence : durée du Reel dite par fmtDuration (comme l'app).
  assert.deepEqual(R.facebook.problems(facebook({ format: 'reel' }), ctx({ duration: 120, fmtDuration: s => `${s / 60} min 30` }), tr),
    ['un Reel Facebook dure de 3 s à 1.5 min 30.'])
  assert.deepEqual(R.facebook.problems(facebook(), ctx({ duration: 120 }), tr), [])
  assert.deepEqual(R.facebook.problems(facebook(), ctx({ kind: 'image', size: 20000 }), tr), ['image trop lourde (10000 o au plus sur Facebook).'])
})

test('récapitulatif : la nature d’abord, partout', () => {
  const rc = { kind: 'video' as const, caption: 'Debussy #piano', title: 'Clair de lune', duration: 30, config }
  const tt = R.tiktok.recap(tiktok({ privacy: 'PUBLIC_TO_EVERYONE', comment: true, coverMs: 41500, aigc: true }), rc, tr)
  assert.deepEqual(Object.fromEntries(tt), { Nature: 'Vidéo', Légende: 'Debussy #piano', Visibilité: 'Tout le monde', Autorisés: 'commentaires',
    Miniature: 'image à 0:41.50', 'Contenu IA': 'oui' })
  assert.deepEqual(R.tiktok.recap(tiktok({ mode: 'draft' }), rc, tr)[0], ['Nature', 'Vidéo'])
  const ig = Object.fromEntries(R.instagram.recap(insta({ collaborators: '@a', coverMs: 2000 }), { ...rc, hasCover: true }, tr))
  assert.equal(ig.Couverture, 'image envoyée à part')
  assert.equal(ig.Collaborateurs, '@a')
  assert.equal('Collaborateurs' in Object.fromEntries(R.instagram.recap(insta(), rc, tr)), false)
  assert.equal(Object.fromEntries(R.youtube.recap(youtube(), rc, tr))['Pour les enfants'], 'à indiquer')
  assert.deepEqual(R.threads.recap(threads(), { ...rc, caption: '', title: 'Titre' }, tr), [['Nature', 'Vidéo'], ['Texte', 'Titre'], ['Qui peut répondre', 'Tout le monde']])
  const th = Object.fromEntries(R.threads.recap(threads({ alt: 'A', igStory: true }), { ...rc, kind: 'image' }, tr))
  assert.equal(th['Texte alternatif'], 'A'); assert.equal(th['Story Instagram'], 'oui')
  // Facebook : le format qui partira vraiment.
  assert.equal(Object.fromEntries(R.facebook.recap(facebook(), rc, tr)).Format, 'Reel')
  assert.equal(Object.fromEntries(R.facebook.recap(facebook(), { ...rc, duration: 200 }, tr)).Format, 'Vidéo classique')
  assert.equal(Object.fromEntries(R.facebook.recap(facebook(), { ...rc, duration: null }, tr)).Format, 'Reel de 3 à 90 s, sinon vidéo')
  assert.deepEqual(R.facebook.recap(facebook({ link: 'https://x.fr' }), { ...rc, kind: 'text', caption: 'Hello' }, tr),
    [['Nature', 'Texte'], ['Texte', 'Hello'], ['Lien', 'https://x.fr']])
})

test('options vers l’API par compte', () => {
  assert.deepEqual(optionsToApi({ platform: 'threads' }, threads({ link: 'https://x.fr' }), { kind: 'text' }), { link: 'https://x.fr' })
  assert.deepEqual(optionsToApi({ platform: 'instagram' }, insta()), { share_to_feed: true })
})
