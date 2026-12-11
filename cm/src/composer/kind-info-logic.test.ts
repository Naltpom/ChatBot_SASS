import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { kindPlatforms, kindRules, POST_KIND_ORDER } from '../core/post-kinds.ts'
import { accountOff, KIND_ICON, kindAccounts, kindInfo, readableSize, ruleText, SIZE_TEXTS, type Tr } from './kind-info-logic.ts'

const tr: Tr = (fr, vars) => fr.replaceAll(/\{(\w+)\}/g, (m, k: string) => (vars && k in vars ? String(vars[k]) : m))
const num = (n: number) => String(n)
const POST_KINDS = {
  video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'],
  image: ['instagram', 'threads', 'facebook'],
  carousel: ['instagram', 'threads'],
}
const acc = (platform: string, patch: Record<string, unknown> = {}) => ({ platform, can_publish: true, mode: 'api', ...patch })

test('une icône par type, toutes différentes', () => {
  assert.deepEqual(Object.keys(KIND_ICON).sort(), [...POST_KIND_ORDER].sort())
  assert.equal(new Set(Object.values(KIND_ICON)).size, POST_KIND_ORDER.length)
  assert.deepEqual(KIND_ICON, {
    video: 'play', image: 'image', text: 'type', carousel: 'layers', story: 'story', audio: 'music', poll: 'list',
    long_text: 'pilcrow', thread: 'thread', document: 'file',
  })
})

test('Instagram géré par la routine : grisé pour une image, avec le motif « Reel seulement »', () => {
  const routine = acc('instagram', { mode: 'routine', id: 1 }), api = acc('instagram', { id: 2 }), threads = acc('threads', { id: 3 })
  assert.equal(accountOff(POST_KINDS, 'image', routine), 'routine')
  assert.equal(accountOff(POST_KINDS, 'video', routine), null)
  assert.deepEqual(kindAccounts(POST_KINDS, 'image', [routine, api, threads]),
    [{ account: api, off: null }, { account: threads, off: null }, { account: routine, off: 'routine' }])
})

test('TikTok grisé pour un carrousel : type absent de son réseau', () => {
  const tiktok = acc('tiktok'), threads = acc('threads')
  assert.equal(accountOff(POST_KINDS, 'carousel', tiktok), 'kind')
  assert.deepEqual(kindAccounts(POST_KINDS, 'carousel', [tiktok, threads]), [{ account: threads, off: null }, { account: tiktok, off: 'kind' }])
})

test('comptes listés : seulement ceux où je peux publier', () => {
  const list = [acc('tiktok', { role: 'viewer' }), acc('youtube', { can_publish: false }), acc('threads', { can_post: false }), acc('facebook')]
  assert.deepEqual(kindAccounts(POST_KINDS, 'video', list).map(r => r.account.platform), ['facebook'])
})

test('plateforme inconnue du référentiel : par son nom, sans règle, à la fin', () => {
  const info = kindInfo('video', { video: ['mastodon', 'tiktok'] })
  assert.deepEqual(info.platforms.map(p => [p.platform, p.label, p.rules.length]), [['tiktok', 'TikTok', kindRules('video', 'tiktok').length], ['mastodon', 'mastodon', 0]])
})

test('réseaux de post_kinds dans l’ordre du registre ; sans post_kinds, ceux du référentiel', () => {
  assert.deepEqual(kindInfo('image', { image: ['facebook', 'instagram'] }).platforms.map(p => p.platform), ['instagram', 'facebook'])
  assert.deepEqual(kindInfo('image', { image: [] }).platforms, [])
  assert.deepEqual(kindInfo('image', null).platforms.map(p => p.platform), kindPlatforms('image').map(p => p.platform))
})

test('phrases des règles : celles de kindRules, pour chaque type et réseau', () => {
  for (const kind of POST_KIND_ORDER) {
    const info = kindInfo(kind, null)
    assert.equal(info.label.length > 0 && info.description.length > 0, true, kind)
    for (const p of info.platforms) assert.deepEqual(p.rules, kindRules(kind, p.platform), `${kind} × ${p.platform}`)
  }
})

test('Vidéo sur YouTube : Short jusqu’à 3 min, vidéo jusqu’à 12 h, 15 min sans chaîne vérifiée', () => {
  const youtube = kindInfo('video', POST_KINDS).platforms.find(p => p.platform === 'youtube')
  assert.ok(youtube)
  assert.equal(ruleText(youtube.rules[1], tr, num), 'Short jusqu’à 3 min ; au-delà, vidéo jusqu’à 12 h (15 min si la chaîne n’est pas vérifiée)')
  assert.equal(youtube.rules[1].byAccount, true)
  assert.equal(ruleText(youtube.rules[0], tr, num), 'Formats : MP4, MOV, WebM')
  assert.equal(ruleText(youtube.rules[2], tr, num), 'Fichier de 1 Go au plus')
})

test('tailles : Go, Mo, Ko ; plafond du serveur pour les réseaux et l’envoi à cm', () => {
  assert.deepEqual(readableSize(1073741824), { text: '{n} Go', n: 1 })
  assert.deepEqual(readableSize(314572800), { text: '{n} Mo', n: 300 })
  assert.deepEqual(readableSize(76800), { text: '{n} Ko', n: 75 })
  assert.deepEqual(readableSize(1610612736), { text: '{n} Go', n: 1.5 })
  const linkedin = kindInfo('video', { video: ['linkedin'] }).platforms[0]
  assert.equal(linkedin.rules.map(r => ruleText(r, tr, num)).find(s => s.startsWith('Fichier')), 'Fichier de 75 Ko à 500 Mo')
  const small = kindInfo('video', POST_KINDS, 500 * 1024 ** 2)
  assert.deepEqual(small.upload.map(r => ruleText(r, tr, num)), ['Fichier de 500 Mo au plus'])
  const tiktok = small.platforms.find(p => p.platform === 'tiktok')
  assert.equal(tiktok?.rules.map(r => ruleText(r, tr, num)).find(s => s.startsWith('Fichier')), 'Fichier de 500 Mo au plus')
  assert.deepEqual(kindInfo('video', POST_KINDS).upload.map(r => ruleText(r, tr, num)), ['Fichier de 1 Go au plus'])
  assert.deepEqual(kindInfo('text', { text: ['threads'] }, 500 * 1024 ** 2).upload, [])
})

test('textes des tailles traduits en anglais', () => {
  const dir = new URL('../i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2])
  assert.deepEqual(Object.values(SIZE_TEXTS).filter(s => !keys.has(s)), [])
})
