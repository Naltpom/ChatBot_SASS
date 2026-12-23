// Registre des plateformes de l'app (lib/platforms.ts) : chaque plateforme du registre partagé a son entrée, et les
// valeurs reprennent celles d'avant le registre (tables écrites à la main dans les écrans).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import {
  APP_PLATFORMS, PLATFORM_IDS, YT_PRIVACY, appCallbackPlatforms, appPlatform, can, draftsLabel, linkedinFileProblems, platformColors, publishedLinkOf, upgradeOf,
  youtubeFormat, type LinkedInOpts, type PodcastOpts, type ProblemContext, type TikTokOpts, type YouTubeOpts,
} from './platforms.ts'
import {
  YT_CATEGORIES, YT_FORMAT_HINT, YT_FORMATS, YT_LICENSES, YT_STUDIO_ONLY, YT_STUDIO_ONLY_HINT, durationProblem, youtubeProblems, type YouTubeConfig,
} from '../core/socle/youtube.ts'
import type { Config } from './api'
import { kindAllows } from '../apps/content/planning/compose.ts'
import { LINK_EXAMPLE } from '../apps/content/planning/sheet.ts'

test('une entrée par plateforme du registre partagé, avec lien publié et logo', () => {
  assert.deepEqual(Object.keys(APP_PLATFORMS).sort(), [...PLATFORM_IDS].sort())
  for (const p of PLATFORM_IDS) {
    assert.ok(publishedLinkOf(p), p)
    assert.ok(APP_PLATFORMS[p].logo.parts.length > 0, p)
  }
  assert.equal(appPlatform('myspace'), undefined)
  assert.equal(can('myspace', 'comments'), false)
  assert.equal(can('myspace', 'comments', true), true)
})

test('couleurs du thème inchangées', () => {
  assert.deepEqual(platformColors('light'), { tiktok: '#1d1d1f', youtube: '#ff0033', instagram: '#c13584', threads: '#000000', facebook: '#0866ff', podcast: '#8940fa', linkedin: '#0a66c2' })
  assert.deepEqual(platformColors('dark'), { tiktok: '#f5f5f7', youtube: '#ff4d6a', instagram: '#e1306c', threads: '#e5e5ea', facebook: '#4599ff', podcast: '#a97bff', linkedin: '#70b5f9' })
})

test('retour OAuth dans l’app : TikTok, YouTube, Instagram (comme les intent filters de app.json)', () => {
  assert.deepEqual(appCallbackPlatforms(), ['tiktok', 'youtube', 'instagram'])
})

test('natures acceptées sans /config.post_kinds : celles du registre partagé', () => {
  const old: Record<string, string[]> = { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'], image: ['threads', 'facebook', 'linkedin'],
    text: ['threads', 'facebook', 'linkedin'], carousel: ['threads', 'linkedin'] }
  for (const [kind, list] of Object.entries(old))
    assert.deepEqual(PLATFORM_IDS.filter(p => kindAllows(null, kind as 'video', p)), list, kind)
})

test('podcast : entrée complète, sans retour OAuth dans l’app', () => {
  const e = APP_PLATFORMS.podcast
  assert.equal(e.appCallback, false)
  assert.equal(e.kindLabel, 'Émission de podcast')
  assert.ok(e.logo.parts.length > 0)
  assert.equal(e.sheet.edit.max, 255)
  assert.deepEqual(e.sheet.diffs({ title: 'Le loup', episode_number: 4, episode_type: 'bonus', explicit: false }, {}),
    [['Titre de l’épisode', 'Le loup'], ['N° d’épisode', '4'], ['Type d’épisode', 'Bonus'], ['Contenu explicite', 'non']])
  assert.deepEqual(e.sheet.diffs({ episode_type: 'full', explicit: null }, {}), [])
})

test('podcast : options écrites puis relues, repli sur le titre et la légende de la publication', () => {
  const c = APP_PLATFORMS.podcast.composer
  const base: PodcastOpts = c.defaults({ platform: 'podcast' })
  assert.deepEqual(base, { title: '', description: '', episode: '', season: '', type: 'full', explicit: '' })
  assert.deepEqual(c.toApi(base, { kind: 'video' }), { episode_type: 'full' })
  const o: PodcastOpts = { title: ' Le loup ', description: 'Un conte.', episode: '12', season: '2', type: 'trailer', explicit: 'no' }
  const api = c.toApi(o, { kind: 'video' })
  assert.deepEqual(api, { title: 'Le loup', description: 'Un conte.', episode_number: 12, season_number: 2, episode_type: 'trailer', explicit: false })
  assert.deepEqual(c.fromApi(api, base), { ...o, title: 'Le loup' })
  assert.deepEqual(c.fromApi({ episode_type: 'inconnu', explicit: 'oui' }, base), base)
  const ctx = { kind: 'video' as const, size: null, duration: 60, creator: undefined, config: null, fmtDuration: String, fmtSize: String }
  assert.deepEqual(c.problems(base, { ...ctx, title: 'Titre commun', caption: 'Légende commune' }), [])
  assert.deepEqual(c.problems(base, { ...ctx, title: '', caption: '' }), ['Le titre est obligatoire.', 'La description est obligatoire.'])
  assert.deepEqual(c.problems({ ...base, episode: 'deux' }, { ...ctx, title: 'T', caption: '' }),
    ['Numéros d’épisode et de saison : nombres entiers de 1 à 100 000.'])
  const recap = c.recap(base, { title: 'Titre commun', caption: 'Légende commune' }, { kind: 'video' })
  assert.deepEqual(recap.slice(0, 2), [['Titre', 'Titre commun'], ['Description', 'Légende commune']])
  assert.deepEqual(recap.at(-1), ['Contenu explicite', 'Comme l’émission'])
})

test('liens publiés et exemples : variante Facebook de l’app', () => {
  assert.deepEqual(LINK_EXAMPLE, {
    tiktok: 'https://www.tiktok.com/@compte/video/…', instagram: 'https://www.instagram.com/reel/…', youtube: 'https://youtube.com/shorts/…',
    threads: 'https://www.threads.com/@compte/post/…', facebook: 'https://www.facebook.com/reel/…', podcast: 'https://open.spotify.com/episode/…',
    linkedin: 'https://www.linkedin.com/feed/update/…',
  })
  assert.equal(publishedLinkOf('facebook')?.pattern.source, String.raw`^https:\/\/((www\.|m\.|web\.)?facebook\.com|fb\.watch)\/\S+`)
})

test('textes « nouvelles permissions » : YouTube et TikTok à part, repli pour une plateforme inconnue', () => {
  assert.equal(upgradeOf('youtube').title, 'YouTube : nouvelle permission')
  assert.equal(upgradeOf('threads').title, '{platform} : nouvelles permissions')
  assert.match(upgradeOf('tiktok').text, /statistiques/)
  assert.doesNotMatch(upgradeOf('tiktok').line, /commentaires/)
  assert.equal(upgradeOf('myspace').text, upgradeOf('threads').text)
})

test('brouillons à terminer dans l’app : libellé de TikTok (capacité inboxDrafts)', () => {
  assert.equal(draftsLabel(), 'À terminer dans TikTok')
})

test('clés i18n du registre : toutes traduites (i18n-check ne voit que les t(\'…\') littéraux)', () => {
  const dir = new URL('./i18n/en/', import.meta.url), keys = new Set<string>()
  for (const f of readdirSync(dir)) {
    const src = readFileSync(new URL(f, dir), 'utf8')
    for (const m of src.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  for (const p of PLATFORM_IDS) {
    const e = APP_PLATFORMS[p]
    const texts = [e.connectHint, e.unavailable, e.kindLabel, e.replyInApp, e.drafts?.label, e.sheet.ownLabel, e.sheet.edit.label,
      e.upgrade.title, e.upgrade.short, e.upgrade.line, e.upgrade.text, e.dm?.windowText, e.dm?.app?.label, e.dm?.accountsLabel]
    for (const k of texts) if (k) assert.ok(keys.has(k), `${p} : ${k}`)
  }
})

test('fiche Threads : choix du sondage, extrait et longueur du texte long, nombre de suites', () => {
  const diffs = APP_PLATFORMS.threads.sheet.diffs
  assert.deepEqual(diffs({ poll_choices: ['Oui', 'Non'] }, {}), [['Choix du sondage', '1. Oui · 2. Non']])
  const long = diffs({ long_text: 'Il était une fois. '.repeat(65).trim() }, {})
  assert.deepEqual(long.map(r => r[0]), ['Texte long', 'Longueur du texte long'])
  assert.ok(long[0][1].endsWith('…') && long[0][1].length === 140)
  assert.match(long[1][1], /^1\s234 \/ 10\s000$/)
  assert.deepEqual(diffs({ thread: ['a', 'b', 'c'], topic_tag: 'cuisine' }, {}), [['Suites du fil', '3'], ['Sujet', 'cuisine']])
  assert.deepEqual(diffs({ topic_tag: 'cuisine', link: 'https://chapote.fr' }, {}), [['Sujet', 'cuisine'], ['Lien', 'https://chapote.fr']])
  assert.deepEqual(diffs({}, {}), [])
  const labels = diffs({ poll_choices: ['a', 'b'], long_text: 'x', thread: ['y'] }, {}).map(r => r[0])
  assert.equal(new Set(labels).size, labels.length)
})

test('LinkedIn : entrée complète, sans retour OAuth dans l’app, sans chiffres', () => {
  const e = APP_PLATFORMS.linkedin
  assert.equal(e.appCallback, false)
  assert.equal(e.kindLabel, 'Profil LinkedIn')
  assert.equal(e.sheet.edit.max, 3000)
  assert.ok(e.statsPending?.({} as never))
  assert.deepEqual(e.sheet.diffs({ visibility: 'CONNECTIONS', alt_text: 'Un chat' }, {}), [['Visible par', 'Vos relations'], ['Texte alternatif', 'Un chat']])
  assert.deepEqual(e.sheet.diffs({ visibility: 'PUBLIC' }, {}), [])
  assert.deepEqual(e.sheet.manualTexts({ text: 'Bonjour' }, 'commun', s => s), [['Texte', 'Bonjour']])
})

test('LinkedIn : options écrites puis relues, texte limité à 3 000 caractères', () => {
  const c = APP_PLATFORMS.linkedin.composer
  const base: LinkedInOpts = c.defaults({ platform: 'linkedin' })
  assert.deepEqual(base, { text: '', visibility: 'PUBLIC', alt: '' })
  assert.deepEqual(c.toApi(base, { kind: 'text' }), { visibility: 'PUBLIC' })
  const o: LinkedInOpts = { text: '(test) @nom #tag * _', visibility: 'CONNECTIONS', alt: ' Un chat ' }
  assert.deepEqual(c.toApi(o, { kind: 'image' }), { visibility: 'CONNECTIONS', text: '(test) @nom #tag * _', alt_text: 'Un chat' })
  assert.deepEqual(c.toApi(o, { kind: 'video' }), { visibility: 'CONNECTIONS', text: '(test) @nom #tag * _' })
  assert.deepEqual(c.fromApi({ text: 'T', visibility: 'CONNECTIONS', alt_text: 'A' }, base), { text: 'T', visibility: 'CONNECTIONS', alt: 'A' })
  assert.deepEqual(c.fromApi({ visibility: 'PRIVATE' }, base), base)
  const ctx = { size: null, duration: null, creator: undefined, config: null, fmtDuration: (n: number) => `${n} s`, fmtSize: (n: number) => `${n} o` }
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'text', title: '', caption: 'x'.repeat(3000) }), [])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'text', title: '', caption: 'x'.repeat(3001) }), ['texte trop long pour LinkedIn (3000 caractères au plus).'])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'text', title: '', caption: '' }), ['écrivez le texte de la publication.'])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'video', title: 'T', caption: '', duration: 2 }), ['une vidéo LinkedIn dure de 3 s à 1800 s.'])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'image', title: 'T', caption: '', size: 11 * 1024 * 1024 }), ['image trop lourde pour LinkedIn (10485760 o au plus).'])
  const recap = c.recap(o, { title: 'Titre', caption: '' }, { kind: 'image' })
  assert.deepEqual(recap, [['Texte', '(test) @nom #tag * _'], ['Visible par', 'Vos relations'], ['Texte alternatif', 'Un chat']])
})

test('LinkedIn : lien avec aperçu sur un texte, durée d’un sondage', () => {
  const c = APP_PLATFORMS.linkedin.composer
  const base: LinkedInOpts = c.defaults({ platform: 'linkedin' })
  const o: LinkedInOpts = { ...base, link: ' https://chapote.fr/blog ', linkTitle: ' Blog ', linkDescription: '', pollDuration: 'SEVEN_DAYS' }
  assert.deepEqual(c.toApi(o, { kind: 'text' }), { visibility: 'PUBLIC', link: 'https://chapote.fr/blog', link_title: 'Blog' })
  assert.deepEqual(c.toApi(o, { kind: 'image' }), { visibility: 'PUBLIC' })
  assert.deepEqual(c.toApi(o, { kind: 'poll' }), { visibility: 'PUBLIC', poll_duration: 'SEVEN_DAYS' })
  assert.deepEqual(c.toApi(base, { kind: 'poll' }), { visibility: 'PUBLIC', poll_duration: 'THREE_DAYS' })
  assert.deepEqual(c.fromApi({ link: 'https://a.b', poll_duration: 'ONE_DAY' }, base), { ...base, link: 'https://a.b', pollDuration: 'ONE_DAY' })
  const ctx = { size: null, duration: null, creator: undefined, config: null, fmtDuration: (n: number) => `${n} s`, fmtSize: (n: number) => `${n} o` }
  assert.deepEqual(c.problems({ ...base, link: 'chapote.fr' }, { ...ctx, kind: 'text', title: '', caption: 'Bonjour' }), ['le lien doit commencer par https://.'])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'poll', title: '', caption: 'q'.repeat(141) }),
    ['question du sondage trop longue pour LinkedIn (140 caractères au plus).'])
  assert.deepEqual(c.recap(o, { title: 'Titre', caption: 'Bonjour' }, { kind: 'poll' }).at(-1), ['Durée du sondage', '1 semaine'])
})

test('TikTok : photo et carrousel sans duo, collage ni miniature, musique au choix', () => {
  const c = APP_PLATFORMS.tiktok.composer
  const o: TikTokOpts = { ...c.defaults({ platform: 'tiktok' }), privacy: 'PUBLIC_TO_EVERYONE', duet: true, stitch: true, coverMs: 1000, music: true }
  const photo = c.toApi(o, { kind: 'carousel', coverImage: true })
  assert.equal(photo.auto_add_music, true)
  for (const k of ['allow_duet', 'allow_stitch', 'cover_timestamp_ms', 'cover_image']) assert.equal(k in photo, false, k)
  const video = c.toApi(o, { kind: 'video' })
  assert.equal('auto_add_music' in video, false)
  assert.equal(video.allow_duet, true)
  assert.equal('auto_add_music' in c.toApi({ ...o, mode: 'draft' }, { kind: 'image' }), false)
  const creator = { can_post: true, creator: { max_video_post_duration_sec: 60 } } as unknown as ProblemContext['creator']
  const ctx = { title: 'T', caption: '', size: null, duration: 120, creator, config: null, fmtDuration: (n: number) => `${n} s`, fmtSize: (n: number) => `${n} o` }
  assert.deepEqual(c.problems(o, { ...ctx, kind: 'carousel', files: [{ name: 'a.jpg' }, { name: 'b.mp4' }] }), ['photos seulement dans un carrousel TikTok (pas de vidéo).'])
  assert.deepEqual(c.problems({ ...o, privacy: '' }, { ...ctx, kind: 'image' }), ['choisissez qui peut voir la publication.'])
  assert.deepEqual(c.recap(o, { title: 'T', caption: 'C' }, { kind: 'image' }).find(r => r[0] === 'Musique'), ['Musique', 'oui'])
})

test('LinkedIn : WebP, vidéo dans un carrousel et vidéo non MP4 signalés (type MIME, sinon extension)', () => {
  const c = APP_PLATFORMS.linkedin.composer
  const base: LinkedInOpts = c.defaults({ platform: 'linkedin' })
  const ctx = { title: 'T', caption: '', size: null, duration: 10, creator: undefined, config: null, fmtDuration: (n: number) => `${n} s`, fmtSize: (n: number) => `${n} o` }
  const webp = 'image JPEG, PNG ou GIF seulement sur LinkedIn (pas de WebP).'
  const mp4 = 'vidéo MP4 seulement sur LinkedIn.'
  const noVideo = 'images seulement dans un carrousel LinkedIn (pas de vidéo).'
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'image', files: [{ name: 'photo.webp', mime: 'image/webp' }] }), [webp])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'image', files: [{ name: 'photo.WEBP' }] }), [webp])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'image', files: [{ name: 'photo.jpg', mime: 'image/jpeg' }] }), [])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'image', files: [{ name: 'anim.gif', mime: 'image/gif' }] }), [])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'video', files: [{ name: 'clip.mov', mime: 'video/quicktime' }] }), [mp4])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'video', files: [{ name: 'clip.mov' }] }), [mp4])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'video', files: [{ name: 'clip.mp4', mime: 'video/mp4' }] }), [])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'carousel', files: [{ name: 'a.jpg', mime: 'image/jpeg' }, { name: 'b.mp4', mime: 'video/mp4' }] }), [noVideo])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'carousel', files: [{ name: 'a.jpg' }, { name: 'b.webp' }] }), [webp])
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'carousel', files: [{ name: 'a.png', mime: 'image/png' }, { name: 'b.jpg', mime: 'image/jpeg' }] }), [])
  // Sans description des fichiers (vidéo de la bibliothèque, appel sans fichiers) : rien à contrôler.
  assert.deepEqual(c.problems(base, { ...ctx, kind: 'video' }), [])
  assert.deepEqual(linkedinFileProblems('text', [{ name: 'x.webp' }]), [])
})

const youtubeConfig = { youtube_max_duration_sec: 180, youtube_long_max_duration_sec: 43200, features: { youtube_long: true } } as Config
const youtubeCtx = (duration: number, config: Config | null, longUploads?: ProblemContext['longUploads']): ProblemContext =>
  ({ kind: 'video', caption: '', title: 'T', size: null, duration, creator: undefined, config, fmtDuration: String, fmtSize: String, longUploads })

test('YouTube : vidéo de 10 min acceptée et présentée comme une vidéo, pas comme un Short', () => {
  const c = APP_PLATFORMS.youtube.composer
  const y: YouTubeOpts = { ...c.defaults({ platform: 'youtube' }), kids: 'no' }
  assert.deepEqual(c.problems(y, youtubeCtx(600, youtubeConfig)), [])
  assert.deepEqual(c.problems(y, youtubeCtx(600, youtubeConfig, 'allowed')), [])
  assert.equal(youtubeFormat(600, youtubeConfig), 'Vidéo')
  assert.equal(youtubeFormat(60, youtubeConfig), 'Short')
  assert.deepEqual(c.problems(y, youtubeCtx(600, { ...youtubeConfig, youtube_long_max_duration_sec: undefined, features: {} })),
    ['vidéo trop longue pour un Short (3 min au plus).'])
  const recap = (coverImage: boolean, duration: number) =>
    Object.fromEntries(c.recap(y, { title: 'T', caption: '' }, { kind: 'video', coverImage, duration, config: youtubeConfig })).Miniature
  assert.equal(recap(true, 600), 'image choisie')
  assert.equal(recap(true, 60), 'choisie par YouTube')
  assert.ok(!YT_PRIVACY.some(([v]) => v === 'scheduled'))
})

test('YouTube : format choisi, repris dans le récapitulatif et la miniature', () => {
  const c = APP_PLATFORMS.youtube.composer
  const y: YouTubeOpts = { ...c.defaults({ platform: 'youtube' }), kids: 'no' }
  const recap = (o: YouTubeOpts, duration: number) =>
    Object.fromEntries(c.recap(o, { title: 'T', caption: '' }, { kind: 'video', coverImage: true, duration, config: youtubeConfig }))
  assert.equal(recap(y, 60).Format, 'Short')
  assert.equal(recap(y, 600).Format, 'Vidéo')
  assert.equal(recap({ ...y, format: 'long' }, 60).Format, 'Vidéo')
  assert.equal(recap({ ...y, format: 'long' }, 60).Miniature, 'image choisie')
  assert.equal(youtubeFormat(60, youtubeConfig, 'long'), 'Vidéo')
  assert.deepEqual(c.problems({ ...y, format: 'short' }, youtubeCtx(600, youtubeConfig)), ['un Short dure 3 min au plus : choisissez « Vidéo ».'])
  assert.deepEqual(c.problems({ ...y, format: 'long' }, youtubeCtx(60, youtubeConfig)), [])
  assert.equal(c.toApi({ ...y, format: 'long' }, { kind: 'video' }).format, 'long')
})

test('YouTube : plus de 15 min refusées sur une chaîne non vérifiée, acceptées sur une chaîne pas encore relevée', () => {
  const c = APP_PLATFORMS.youtube.composer
  const y: YouTubeOpts = { ...c.defaults({ platform: 'youtube' }), kids: 'no' }
  const unverified = 'chaîne YouTube non vérifiée : 15 min au plus (vérification dans YouTube Studio).'
  assert.deepEqual(c.problems(y, youtubeCtx(1000, youtubeConfig, 'eligible')), [unverified])
  assert.deepEqual(c.problems(y, youtubeCtx(1000, youtubeConfig, 'disallowed')), [unverified])
  assert.deepEqual(c.problems(y, youtubeCtx(1000, youtubeConfig, null)), [])
  assert.deepEqual(c.problems(y, youtubeCtx(1000, youtubeConfig, 'allowed')), [])
})

test('YouTube : libellés et messages du code commun traduits en anglais', () => {
  const dir = new URL('./i18n/en/', import.meta.url), keys = new Set<string>()
  for (const f of readdirSync(dir)) {
    const src = readFileSync(new URL(f, dir), 'utf8')
    for (const m of src.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) keys.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
  }
  const c = APP_PLATFORMS.youtube.composer
  const bad: YouTubeOpts = { ...c.defaults({ platform: 'youtube' }), title: '<'.repeat(101), description: 'é'.repeat(2501), tags: 'x'.repeat(501),
    language: 'français', visibility: 'scheduled', playlists: Array.from({ length: 6 }, (_, i) => ({ title: String(i) })) }
  const config: YouTubeConfig = youtubeConfig
  const problems = [...youtubeProblems(bad, { duration: 50000, config }), durationProblem(1000, config, 'eligible'), durationProblem(200, {}, null),
    durationProblem(200, config, null, 'short')]
  const labels = [...[...YT_PRIVACY, ...YT_LICENSES, ...YT_CATEGORIES, ...YT_FORMATS].map(([, l]) => l), ...YT_STUDIO_ONLY, YT_STUDIO_ONLY_HINT, YT_FORMAT_HINT,
    youtubeFormat(600, youtubeConfig), youtubeFormat(60, youtubeConfig)]
  for (const k of [...labels, ...problems.flatMap(p => (p ? [p, `{account} : ${p}`] : []))]) assert.ok(keys.has(k), k)
})

test('TikTok : couverture importée envoyée seulement en publication directe avec une image', () => {
  const c = appPlatform('tiktok').composer
  const o = { mode: 'direct' as const, privacy: 'SELF_ONLY', comment: false, duet: false, stitch: false, commercial: false, yourBrand: false, branded: false, text: '' }
  assert.equal(c.toApi(o, { kind: 'video', coverImage: true }).cover_image, true)
  assert.equal(c.toApi(o, { kind: 'video' }).cover_image, undefined)
  assert.equal(c.toApi({ ...o, mode: 'draft' }, { kind: 'video', coverImage: true }).cover_image, undefined)
  const extra = { kind: 'video' as const, coverImage: true }
  assert.deepEqual(c.recap(o, { title: '', caption: '' }, extra as never).find(([k]) => k === 'Miniature'), ['Miniature', 'image importée, ajoutée à la fin de la vidéo'])
  assert.deepEqual(appPlatform('tiktok').sheet.diffs({ mode: 'direct', cover_image: true }, { status: 'SCHEDULED' }), [['Miniature', 'image importée, ajoutée à la fin de la vidéo']])
})
