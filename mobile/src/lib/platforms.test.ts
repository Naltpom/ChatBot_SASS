// Registre des plateformes de l'app (lib/platforms.ts) : chaque plateforme du registre partagé a son entrée, et les
// valeurs reprennent celles d'avant le registre (tables écrites à la main dans les écrans).
import test from 'node:test'
import assert from 'node:assert/strict'
import { APP_PLATFORMS, PLATFORM_IDS, appCallbackPlatforms, appPlatform, platformColors, platformHas, publishedLinkOf, upgradeOf } from './platforms.ts'
import { kindAllows } from '../features/planning/compose.ts'
import { LINK_EXAMPLE } from '../features/planning/sheet.ts'

test('une entrée par plateforme du registre partagé, avec lien publié et logo', () => {
  assert.deepEqual(Object.keys(APP_PLATFORMS).sort(), [...PLATFORM_IDS].sort())
  for (const p of PLATFORM_IDS) {
    assert.ok(publishedLinkOf(p), p)
    assert.ok(APP_PLATFORMS[p].logo.parts.length > 0, p)
  }
  assert.equal(appPlatform('myspace'), undefined)
  assert.equal(platformHas('myspace', 'comments'), false)
  assert.equal(platformHas('myspace', 'comments', true), true)
})

test('couleurs du thème inchangées', () => {
  assert.deepEqual(platformColors('light'), { tiktok: '#1d1d1f', youtube: '#ff0033', instagram: '#c13584', threads: '#000000', facebook: '#0866ff' })
  assert.deepEqual(platformColors('dark'), { tiktok: '#f5f5f7', youtube: '#ff4d6a', instagram: '#e1306c', threads: '#e5e5ea', facebook: '#4599ff' })
})

test('retour OAuth dans l’app : TikTok, YouTube, Instagram (comme les intent filters de app.json)', () => {
  assert.deepEqual(appCallbackPlatforms(), ['tiktok', 'youtube', 'instagram'])
})

test('natures acceptées sans /config.post_kinds : mêmes que l’ancien repli', () => {
  const old: Record<string, string[]> = { video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'], image: ['threads', 'facebook'], text: ['threads', 'facebook'], carousel: ['threads'] }
  for (const [kind, list] of Object.entries(old))
    assert.deepEqual(PLATFORM_IDS.filter(p => kindAllows(null, kind as 'video', p)), list, kind)
})

test('liens publiés et exemples : variante Facebook de l’app', () => {
  assert.deepEqual(LINK_EXAMPLE, {
    tiktok: 'https://www.tiktok.com/@compte/video/…', instagram: 'https://www.instagram.com/reel/…', youtube: 'https://youtube.com/shorts/…',
    threads: 'https://www.threads.com/@compte/post/…', facebook: 'https://www.facebook.com/reel/…',
  })
  assert.equal(publishedLinkOf('facebook')!.pattern.source, String.raw`^https:\/\/((www\.|m\.|web\.)?facebook\.com|fb\.watch)\/\S+`)
})

test('textes « nouvelles permissions » : YouTube à part, repli d’avant pour une plateforme inconnue', () => {
  assert.equal(upgradeOf('youtube').title, 'YouTube : nouvelle permission')
  assert.equal(upgradeOf('threads').title, '{platform} : nouvelles permissions')
  assert.equal(upgradeOf('tiktok').text, upgradeOf('threads').text)
  assert.equal(upgradeOf('myspace').text, upgradeOf('threads').text)
})
