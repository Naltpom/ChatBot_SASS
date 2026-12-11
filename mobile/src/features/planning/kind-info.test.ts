import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Account, Config } from '../../lib/api'
import { POST_KIND_ORDER, kindRules } from '../../core/post-kinds.ts'
import { PATHS } from '../../ui/icons.ts'
import { KIND_ICON, kindInfo, ruleLine, ruleSize, type InfoFormat } from './kind-info.ts'

const fill = (fr: string, vars?: Record<string, string | number>) =>
  vars ? fr.replaceAll(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : fr
const F: InfoFormat = { t: fill, number: String }

const config = {
  max_upload_bytes: 500 * 1024 ** 2,
  post_kinds: { video: ['youtube', 'tiktok', 'mastodon'], carousel: ['threads'], text: ['threads'] },
} as unknown as Pick<Config, 'post_kinds' | 'max_upload_bytes'>

const account = (platform: string, id: number, extra: Partial<Account> = {}) => ({
  platform, id, name: `${platform} ${id}`, avatar_url: null, can_publish: true, needs_reconnect: false, ...extra,
}) as Account

test('Vidéo : YouTube annonce le Short, la vidéo longue et la chaîne non vérifiée, chiffres du référentiel', () => {
  const info = kindInfo('video', config, [], F)
  const yt = info.platforms.find(p => p.platform === 'youtube')
  assert.ok(yt)
  assert.equal(yt.rules[1].text, 'Short jusqu’à 3 min ; au-delà, vidéo jusqu’à 12 h (15 min si la chaîne n’est pas vérifiée)')
  assert.equal(yt.rules[1].byAccount, 'selon le compte')
  assert.equal(info.label, 'Vidéo')
  assert.ok(info.description)
})

test('plateformes de post_kinds dans l’ordre du registre, inconnue à la fin par son nom, sans règle', () => {
  const info = kindInfo('video', config, [], F)
  assert.deepEqual(info.platforms.map(p => p.label), ['TikTok', 'YouTube', 'mastodon'])
  assert.deepEqual(info.platforms.at(-1)?.rules, [])
})

test('phrases = règles du référentiel, valeurs formatées', () => {
  for (const [kind, platform] of [['video', 'tiktok'], ['video', 'instagram'], ['carousel', 'threads'], ['poll', 'threads'], ['video', 'linkedin']] as const) {
    const rules = kindRules(kind, platform)
    const info = kindInfo(kind, { ...config, post_kinds: { [kind]: [platform] } }, [], F)
    assert.equal(info.platforms[0].rules.length, rules.length, `${kind}/${platform}`)
    assert.deepEqual(info.platforms[0].rules, rules.map(r => ruleLine(r, F)))
  }
  const tiktok = kindInfo('video', config, [], F).platforms[0].rules.map(r => r.text)
  assert.deepEqual(tiktok.slice(0, 3), ['Formats : MP4, MOV, WebM', 'Durée : 10 min au plus', 'Fichier de 1 Go au plus'])
  const insta = kindInfo('video', { ...config, post_kinds: { video: ['instagram'] } }, [], F).platforms[0].rules.map(r => r.text)
  assert.ok(insta.includes('Durée : de 3 s à 15 min'))
  assert.ok(insta.includes('Fichier de 300 Mo au plus'))
  const linkedin = kindInfo('video', { ...config, post_kinds: { video: ['linkedin'] } }, [], F).platforms[0].rules.map(r => r.text)
  assert.ok(linkedin.includes('Fichier de 75 Ko à 500 Mo'))
})

test('tailles en Ko, Mo, Go', () => {
  assert.equal(ruleSize(76800, F), '75 Ko')
  assert.equal(ruleSize(8 * 1024 ** 2, F), '8 Mo')
  assert.equal(ruleSize(1024 ** 3, F), '1 Go')
  assert.equal(ruleSize(1.5 * 1024 ** 3, F), '1.5 Go')
})

test('plafond d’envoi : celui du serveur, aucun pour un type sans fichier', () => {
  assert.equal(kindInfo('video', config, [], F).upload?.text, 'Fichier de 500 Mo au plus')
  assert.equal(kindInfo('video', null, [], F).upload?.text, 'Fichier de 1 Go au plus')
  assert.equal(kindInfo('text', config, [], F).upload, null)
})

test('comptes publiables : compatibles d’abord, incompatibles avec « Pas de « type » sur réseau », les autres retirés', () => {
  const accounts = [
    account('tiktok', 1), account('threads', 2), account('youtube', 3, { can_publish: false }),
    account('instagram', 4, { role: 'viewer' }), account('threads', 5),
  ]
  const info = kindInfo('carousel', config, accounts, F)
  assert.deepEqual(info.accounts.map(a => [a.account.id, a.reason]), [
    [2, null], [5, null], [1, 'Pas de « Carrousel » sur TikTok'],
  ])
})

test('textes de taille traduits', () => {
  const dir = new URL('../../i18n/en/', import.meta.url).pathname
  const entry = /^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm
  const keys = new Set<string>()
  for (const f of readdirSync(dir)) for (const m of readFileSync(join(dir, f), 'utf8').matchAll(entry)) keys.add(m[2])
  for (const k of ['{n} Ko', '{n} Mo', '{n} Go']) assert.ok(keys.has(k), k)
})

test('chaque type a une icône du jeu de l’app, distincte des autres', () => {
  for (const k of POST_KIND_ORDER) assert.ok(KIND_ICON[k] in PATHS, k)
  assert.equal(new Set(Object.values(KIND_ICON)).size, POST_KIND_ORDER.length)
})
