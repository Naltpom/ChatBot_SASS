// Registre des plateformes de l'app (lib/platforms.ts) : chaque plateforme du registre partagé a son entrée, et les
// valeurs reprennent celles d'avant le registre (tables écrites à la main dans les écrans).
import test from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { APP_PLATFORMS, PLATFORM_IDS, appCallbackPlatforms, appPlatform, can, draftsLabel, platformColors, publishedLinkOf, upgradeOf } from './platforms.ts'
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
