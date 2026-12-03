// FICHIER COPIÉ depuis shared/cm-core/platforms.test.ts : ne le modifiez pas ici (node shared/sync.mjs).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ACCOUNT_KEY_RE, META_PLATFORMS, PLATFORMS, PLATFORM_IDS, PLATFORM_LABEL, POST_KINDS, can, configEnabled, isPlatform, isPlatformWith, oauthPath, platformDef, platformOfKey,
  platformsWhere, type PlatformWith,
  commentUrl, threadsLength,
} from './platforms.ts'
import { PLATFORM_ORDER, parseAccountKey, profileUrl } from './accounts.ts'

test('ordre et noms du registre', () => {
  assert.deepEqual(PLATFORM_IDS, ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(PLATFORM_ORDER, ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(PLATFORMS.map(d => d.label), ['TikTok', 'YouTube', 'Instagram', 'Threads', 'Facebook'])
  assert.deepEqual(PLATFORMS.map(d => d.signupHint),
    ['Compte TikTok', 'Chaîne YouTube (Shorts)', 'Compte pro ou créateur', 'Profil Threads', 'Page Facebook'])
  assert.ok(isPlatform('threads') && !isPlatform('drive') && !isPlatform(undefined) && !isPlatform('toString'))
  assert.equal(platformDef('facebook').id, 'facebook')
})

test('clé de compte : même motif que /^(tiktok|youtube|instagram|threads|facebook):(\\d{1,10})$/', () => {
  assert.equal(ACCOUNT_KEY_RE.source, /^(tiktok|youtube|instagram|threads|facebook):(\d{1,10})$/.source)
  assert.equal(ACCOUNT_KEY_RE.flags, '')
  assert.deepEqual(parseAccountKey('threads:12'), { platform: 'threads', id: 12 })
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
})

test('capacités et routes communes', () => {
  assert.deepEqual(platformsWhere(d => d.oauth === 'meta'), ['instagram', 'threads', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.optIn), ['threads', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.dm), ['instagram', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.privateReply), ['instagram', 'facebook'])
  assert.deepEqual(platformsWhere(d => !d.comments), ['tiktok'])
  assert.deepEqual(platformsWhere(d => d.keywordReplies), ['instagram'])
  assert.deepEqual(platformsWhere(d => d.trials), ['instagram'])
  assert.deepEqual(platformsWhere(d => d.pagePicker), ['facebook'])
  assert.deepEqual(platformsWhere(d => d.hasCategory), ['facebook'])
  assert.deepEqual(platformsWhere(d => d.countsPosts), ['threads', 'facebook'])
  // Repli des natures de l'app (config.post_kinds absent).
  assert.deepEqual(platformsWhere(d => d.kinds.includes('video')), ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('image')), ['threads', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('text')), ['threads', 'facebook'])
  assert.deepEqual(platformsWhere(d => d.kinds.includes('carousel')), ['threads'])
  assert.deepEqual(PLATFORMS.map(d => [d.textKey, d.editKey]),
    [['title', 'title'], ['description', 'title'], ['caption', 'caption'], ['text', 'text'], ['description', 'description']])
  assert.deepEqual(PLATFORMS.map(d => [d.disconnect.path(7), d.disconnect.withOrg]), [
    ['/api/tiktok/accounts/7', false], ['/api/youtube/accounts/7', false], ['/api/cm/instagram/accounts/7', true],
    ['/api/cm/threads/accounts/7', true], ['/api/cm/facebook/pages/7', true]])
  assert.equal(oauthPath('tiktok', 'start'), '/api/tiktok/oauth/start')
  assert.equal(oauthPath('threads', 'exchange'), '/api/cm/threads/oauth/exchange')
  const config = { tiktok: true, youtube: false, instagram_api: true, threads: undefined, facebook: true }
  assert.deepEqual(PLATFORM_IDS.map(p => configEnabled(config, p)), [true, false, true, false, true])
  assert.equal(configEnabled(null, 'tiktok'), false)
})

test('liens publiés communs (Facebook : variante de chaque projet)', () => {
  const ok = (p: 'tiktok' | 'youtube' | 'instagram' | 'threads', s: string) => platformDef(p).publishedLink!.pattern.test(s)
  assert.ok(ok('tiktok', 'https://vt.tiktok.com/abc'))
  assert.ok(ok('youtube', 'https://youtu.be/abcdef') && !ok('youtube', 'https://youtu.be/abc'))
  assert.ok(ok('instagram', 'https://www.instagram.com/reel/Cx1'))
  assert.ok(ok('threads', 'https://www.threads.net/@a.b/post/X1') && !ok('threads', 'https://www.threads.com/a/post/X'))
  assert.equal(platformDef('facebook').publishedLink, undefined)
  assert.deepEqual(PLATFORMS.filter(d => d.publishedLink).map(d => d.publishedLink!.example), [
    'https://www.tiktok.com/@compte/video/…', 'https://youtube.com/shorts/…', 'https://www.instagram.com/reel/…',
    'https://www.threads.com/@compte/post/…'])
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

test('threadsLength : un emoji ou un symbole compte pour sa longueur en UTF-8 (règle de l\'API)', () => {
  assert.equal(threadsLength('Bonjour é'), 9)
  assert.equal(threadsLength('🎹'), 4)
  assert.equal(threadsLength('☀'), 3)
  assert.equal(threadsLength(''), 0)
})

test('noms affichés, plateformes de Meta et natures de publication', () => {
  assert.deepEqual(PLATFORM_LABEL, { tiktok: 'TikTok', youtube: 'YouTube', instagram: 'Instagram', threads: 'Threads', facebook: 'Facebook' })
  assert.deepEqual(META_PLATFORMS, ['instagram', 'threads', 'facebook'])
  assert.deepEqual(POST_KINDS, ['video', 'image', 'text', 'carousel'])
})
