// Registre des plateformes de l'app (lib/platforms.ts) : chaque plateforme du registre partagé a son entrée, et les
// valeurs reprennent celles d'avant le registre (tables écrites à la main dans les écrans).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { APP_PLATFORMS, PLATFORM_IDS, appCallbackPlatforms, appPlatform, can, draftsLabel, linkedinFileProblems, platformColors, publishedLinkOf, upgradeOf, type LinkedInOpts, type PodcastOpts } from './platforms.ts'
import { kindAllows } from '../features/planning/compose.ts'
import { LINK_EXAMPLE } from '../features/planning/sheet.ts'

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

test('textes « nouvelles permissions » : YouTube à part, repli d’avant pour une plateforme inconnue', () => {
  assert.equal(upgradeOf('youtube').title, 'YouTube : nouvelle permission')
  assert.equal(upgradeOf('threads').title, '{platform} : nouvelles permissions')
  assert.equal(upgradeOf('tiktok').text, upgradeOf('threads').text)
  assert.equal(upgradeOf('myspace').text, upgradeOf('threads').text)
})

test('brouillons à terminer dans l’app : libellé de TikTok (capacité inboxDrafts)', () => {
  assert.equal(draftsLabel(), 'À terminer dans TikTok')
})

test('clés i18n du registre : toutes traduites (i18n-check ne voit que les t(\'…\') littéraux)', () => {
  const dir = new URL('../i18n/en/', import.meta.url), keys = new Set<string>()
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
