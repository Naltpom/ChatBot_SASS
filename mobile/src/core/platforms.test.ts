// FICHIER COPIÉ depuis shared/cm-core/platforms.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ACCOUNT_KEY_RE, PLATFORMS, PLATFORMS_HEADER, PLATFORMS_HEADER_VALUE, PLATFORM_IDS, can, configEnabled, isOAuth, isPlatform, isPlatformWith, oauthPath, platformDef, platformOfKey,
  platformsWhere, type PlatformWith,
  commentUrl, threadsLength,
} from './platforms.ts'
import { PLATFORM_ORDER, parseAccountKey, profileUrl } from './accounts.ts'

test('ordre et noms du registre', () => {
  assert.deepEqual(PLATFORM_IDS, ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(PLATFORM_ORDER, ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(PLATFORMS.map(d => d.label), ['TikTok', 'YouTube', 'Instagram', 'Threads', 'Facebook', 'Podcast', 'LinkedIn'])
  assert.deepEqual(PLATFORMS.map(d => d.signupHint),
    ['Compte TikTok', 'Chaîne YouTube (Shorts)', 'Compte pro ou créateur', 'Profil Threads', 'Page Facebook', 'Émission de podcast', 'Profil LinkedIn'])
  assert.ok(isPlatform('threads') && !isPlatform('drive') && !isPlatform(undefined) && !isPlatform('toString'))
  assert.equal(platformDef('facebook').id, 'facebook')
})

test('clé de compte : même motif que /^(tiktok|youtube|instagram|threads|facebook|podcast|linkedin):(\\d{1,10})$/', () => {
  assert.equal(ACCOUNT_KEY_RE.source, /^(tiktok|youtube|instagram|threads|facebook|podcast|linkedin):(\d{1,10})$/.source)
  assert.equal(ACCOUNT_KEY_RE.flags, '')
  assert.deepEqual(parseAccountKey('threads:12'), { platform: 'threads', id: 12 })
  assert.ok(ACCOUNT_KEY_RE.test('podcast:3'))
  assert.deepEqual(parseAccountKey('podcast:3'), { platform: 'podcast', id: 3 })
  assert.deepEqual(parseAccountKey('facebook:0001'), { platform: 'facebook', id: 1 })
  for (const bad of ['drive:1', 'tiktok:', 'tiktok:12345678901', ' tiktok:1', 'TIKTOK:1', null, undefined, ''])
    assert.equal(parseAccountKey(bad), null)
  // Sans état entre deux appels (pas de drapeau g).
  assert.deepEqual([parseAccountKey('youtube:3'), parseAccountKey('youtube:3')], [{ platform: 'youtube', id: 3 }, { platform: 'youtube', id: 3 }])
})

test('lien de profil : valeurs d\'avant le registre', () => {
  assert.equal(profileUrl({ platform: 'tiktok', username: 'a b' }), 'https://www.tiktok.com/@a%20b')
  assert.equal(profileUrl({ platform: 'tiktok', handle: 'x' }), null)
  assert.equal(profileUrl({ platform: 'instagram', username: 'chapote.fr' }), 'https://www.instagram.com/chapote.fr/')
  assert.equal(profileUrl({ platform: 'instagram' }), null)
  assert.equal(profileUrl({ platform: 'threads', username: 'chapote' }), 'https://www.threads.com/@chapote')
  assert.equal(profileUrl({ platform: 'facebook', username: 'MaPage' }), 'https://www.facebook.com/MaPage')
  assert.equal(profileUrl({ platform: 'facebook', page_id: '1234' }), 'https://www.facebook.com/1234')
  assert.equal(profileUrl({ platform: 'facebook', username: 'u', page_id: '1' }), 'https://www.facebook.com/u')
  assert.equal(profileUrl({ platform: 'facebook' }), null)
  assert.equal(profileUrl({ platform: 'youtube', handle: '@Chaîne' }), 'https://www.youtube.com/@Cha%C3%AEne')
  assert.equal(profileUrl({ platform: 'youtube', handle: 'a/b' }), 'https://www.youtube.com/@a%2Fb')
  assert.equal(profileUrl({ platform: 'youtube', username: 'x' }), null)
  assert.equal(profileUrl({ platform: 'drive', username: 'x' }), null)
  assert.equal(profileUrl({ platform: 'podcast', username: 'contes' }), null)
  assert.equal(profileUrl({ platform: 'linkedin', username: 'jeanne-dupont' }), null)
})

test('capacités et routes communes', () => {
  assert.deepEqual(platformsWhere(d => d.oauth === 'meta'), ['instagram', 'threads', 'facebook', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.optIn), ['threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.dm), ['instagram', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.privateReply), ['instagram', 'facebook'])
  assert.deepEqual(platformsWhere(d => !d.comments), ['tiktok', 'podcast', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.keywordReplies), ['instagram'])
  assert.deepEqual(platformsWhere(d => d.trials), ['instagram'])
  assert.deepEqual(platformsWhere(d => d.pagePicker), ['facebook'])
  assert.deepEqual(platformsWhere(d => d.hasCategory), ['facebook'])
  assert.deepEqual(platformsWhere(d => d.countsPosts), ['threads', 'facebook', 'linkedin'])
  // Repli des natures de l'app (config.post_kinds absent).
  assert.deepEqual(platformsWhere(d => d.kinds.includes('video')), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'podcast', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('image')), ['threads', 'facebook', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('text')), ['threads', 'facebook', 'linkedin'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('carousel')), ['threads', 'linkedin'])
  assert.deepEqual(PLATFORMS.map(d => [d.textKey, d.editKey]),
    [['title', 'title'], ['description', 'title'], ['caption', 'caption'], ['text', 'text'], ['description', 'description'],
      ['description', 'title'], ['text', 'text']])
  assert.deepEqual(PLATFORMS.map(d => [d.disconnect.path(7), d.disconnect.withOrg]), [
    ['/api/tiktok/accounts/7', false], ['/api/youtube/accounts/7', false], ['/api/cm/instagram/accounts/7', true],
    ['/api/cm/threads/accounts/7', true], ['/api/cm/facebook/pages/7', true], ['/api/cm/podcast/accounts/7', true],
    ['/api/cm/linkedin/accounts/7', true]])
  assert.equal(oauthPath('tiktok', 'start'), '/api/tiktok/oauth/start')
  assert.equal(oauthPath('threads', 'exchange'), '/api/cm/threads/oauth/exchange')
  const config = { tiktok: true, youtube: false, instagram_api: true, threads: undefined, facebook: true, podcast: true }
  assert.deepEqual(PLATFORM_IDS.map(p => configEnabled(config, p)), [true, false, true, false, true, true, false])
  assert.equal(configEnabled(null, 'tiktok'), false)
})

test('podcast : connexion par formulaire, sans OAuth ni boîte, chiffre des vues seulement', () => {
  const d = platformDef('podcast')
  assert.equal(d.oauth, 'form')
  assert.equal(d.configFlag, 'podcast')
  assert.deepEqual(platformsWhere(x => isOAuth(x.id)), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook', 'linkedin'])
  assert.equal(isOAuth('podcast'), false)
  assert.throws(() => oauthPath('podcast', 'start'))
  assert.deepEqual(d.metrics, ['views'])
  assert.deepEqual(d.kinds, ['video', 'audio'])
  assert.deepEqual(platformsWhere(x => x.kinds.includes('audio')), ['podcast'])
  assert.equal(d.comments || d.privateReply || d.dm || d.keywordReplies || d.trials || d.inboxDrafts || d.pagePicker, false)
  assert.equal(d.profileUrl({ username: 'contes' }), null)
  assert.ok(d.publishedLink?.pattern.test('https://podcasts.apple.com/fr/podcast/x/id1') && !d.publishedLink.pattern.test('http://a.b'))
})

test('en-tête des plateformes connues : les ids du registre, podcast et LinkedIn compris', () => {
  assert.equal(PLATFORMS_HEADER, 'X-Chapote-Platforms')
  assert.equal(PLATFORMS_HEADER_VALUE, 'tiktok,youtube,instagram,threads,facebook,podcast,linkedin')
  assert.deepEqual(PLATFORMS_HEADER_VALUE.split(','), [...PLATFORM_IDS])
})

test('liens publiés communs (Facebook : variante de chaque projet)', () => {
  const ok = (p: 'tiktok' | 'youtube' | 'instagram' | 'threads', s: string) => { const link = platformDef(p).publishedLink; assert.ok(link); return link.pattern.test(s) }
  assert.ok(ok('tiktok', 'https://vt.tiktok.com/abc'))
  assert.ok(ok('youtube', 'https://youtu.be/abcdef') && !ok('youtube', 'https://youtu.be/abc'))
  assert.ok(ok('instagram', 'https://www.instagram.com/reel/Cx1'))
  assert.ok(ok('threads', 'https://www.threads.net/@a.b/post/X1') && !ok('threads', 'https://www.threads.com/a/post/X'))
  assert.equal(platformDef('facebook').publishedLink, undefined)
  assert.deepEqual(PLATFORMS.flatMap(d => (d.publishedLink ? [d.publishedLink.example] : [])), [
    'https://www.tiktok.com/@compte/video/…', 'https://youtube.com/shorts/…', 'https://www.instagram.com/reel/…',
    'https://www.threads.com/@compte/post/…', 'https://open.spotify.com/episode/…', 'https://www.linkedin.com/feed/update/…'])
})

test('LinkedIn : profil personnel connecté par les routes /api/cm, sans chiffres ni boîte de réception', () => {
  const d = platformDef('linkedin')
  assert.equal(PLATFORM_IDS.at(-1), 'linkedin')
  assert.equal(d.configFlag, 'linkedin')
  assert.equal(d.optIn, true)
  assert.equal(oauthPath('linkedin', 'start'), '/api/cm/linkedin/oauth/start')
  assert.equal(oauthPath('linkedin', 'exchange'), '/api/cm/linkedin/oauth/exchange')
  assert.deepEqual([d.disconnect.path(3), d.disconnect.withOrg], ['/api/cm/linkedin/accounts/3', true])
  assert.deepEqual(d.kinds, ['video', 'image', 'text', 'carousel', 'document'])
  assert.deepEqual(platformsWhere(x => x.kinds.includes('document')), ['linkedin'])
  assert.deepEqual(d.metrics, [])
  assert.deepEqual([d.textKey, d.editKey], ['text', 'text'])
  assert.equal(d.comments || d.privateReply || d.dm || d.keywordReplies || d.trials || d.inboxDrafts || d.pagePicker || d.hasCategory, false)
  assert.equal(d.profileUrl({ username: 'jeanne' }), null)
  assert.equal(configEnabled({ linkedin: true }, 'linkedin'), true)
  assert.equal(configEnabled({ linkedin: false }, 'linkedin'), false)
  assert.equal(configEnabled({ tiktok: true }, 'linkedin'), false)
  assert.deepEqual(parseAccountKey('linkedin:9'), { platform: 'linkedin', id: 9 })
  const link = d.publishedLink
  assert.ok(link)
  assert.ok(link.pattern.test('https://www.linkedin.com/feed/update/urn:li:share:7000000000000000000/'))
  assert.ok(link.pattern.test('https://linkedin.com/posts/jeanne_titre-activity-7000-abcd'))
  assert.ok(!link.pattern.test('https://www.linkedin.com/in/jeanne') && !link.pattern.test('http://www.linkedin.com/feed/update/x'))
})

test('capacités : lecture tolérante, types dérivés, plateforme d\'une clé', () => {
  assert.deepEqual(platformsWhere(d => d.dm), ['instagram', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.inboxDrafts), ['tiktok'])
  assert.equal(can('instagram', 'dm'), true)
  assert.equal(can('tiktok', 'comments'), false)
  assert.equal(can('myspace', 'comments'), false)
  assert.equal(can('myspace', 'comments', true), true)
  assert.equal(can(null, 'dm'), false)
  assert.equal(isPlatformWith('facebook', 'dm') && isPlatformWith('instagram', 'dm'), true)
  assert.equal(isPlatformWith('threads', 'dm') || isPlatformWith('myspace', 'dm'), false)
  const dm: PlatformWith<'dm'>[] = ['instagram', 'facebook']
  assert.equal(dm.length, 2)
  assert.equal(platformOfKey('youtube:12'), 'youtube')
  assert.equal(platformOfKey('threads:abc'), 'threads')
  assert.equal(platformOfKey('drive:1'), null)
  assert.equal(platformOfKey('tiktok'), null)
})

test('commentUrl : YouTube avec lc=, sinon le lien de la publication', () => {
  assert.equal(commentUrl({ platform: 'youtube', media_id: 'abc', external_id: 'Ug1', video_url: 'https://youtu.be/abc' }), 'https://www.youtube.com/watch?v=abc&lc=Ug1')
  assert.equal(commentUrl({ platform: 'instagram', media_id: '1', external_id: '2', video_url: 'https://www.instagram.com/reel/x/' }), 'https://www.instagram.com/reel/x/')
  assert.equal(commentUrl({ platform: 'tiktok' }), null)
})

test('threadsLength : même compte que threads_len de l\'API', () => {
  assert.equal(threadsLength('Bonjour é'), 9)
  assert.equal(threadsLength('🎹'), 4)
  assert.equal(threadsLength('☀'), 3)
  assert.equal(threadsLength('✓'), 3)
  assert.equal(threadsLength('€'), 1)
  assert.equal(threadsLength('❤️'), 4)
  assert.equal(threadsLength('👨‍👩‍👧'), 14)
  assert.equal(threadsLength(''), 0)
})
