import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { Account, Config } from '../../../lib/api'
import { kindRules, type RuleFormat } from '../../../core/apps/content/composer/post-kinds.ts'
import { gridKinds, kindCards, offeredKinds } from './compose.ts'
import { kindInfo, ruleLine } from './kind-info.ts'

const fill = (fr: string, vars?: Record<string, string | number>) =>
  vars ? fr.replaceAll(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m)) : fr
const F: RuleFormat = { t: fill, num: String }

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
  assert.equal(yt.rules[1].text, 'Short jusqu’à 3\u00a0min ; au-delà, vidéo jusqu’à 12\u00a0h (15\u00a0min si la chaîne n’est pas vérifiée)')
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
  assert.deepEqual(tiktok.slice(0, 3), ['Formats : MP4, MOV, WebM', 'Durée : 10\u00a0min au plus', 'Fichier de 3.7\u00a0Go au plus'])
  const insta = kindInfo('video', { ...config, post_kinds: { video: ['instagram'] } }, [], F).platforms[0].rules.map(r => r.text)
  assert.ok(insta.includes('Durée : de 3\u00a0s à 15\u00a0min'))
  assert.ok(insta.includes('Fichier de 300\u00a0Mo au plus'))
  const linkedin = kindInfo('video', { ...config, post_kinds: { video: ['linkedin'] } }, [], F).platforms[0].rules.map(r => r.text)
  assert.ok(linkedin.includes('Fichier de 75\u00a0Ko à 500\u00a0Mo'))
})

test('plafond d’envoi : celui du serveur sur la seule ligne globale, aucun pour un type sans fichier', () => {
  const info = kindInfo('video', config, [], F)
  assert.deepEqual(info.upload, { text: 'Tous les réseaux : Fichier de 500\u00a0Mo au plus', byAccount: null })
  assert.ok(info.platforms[0].rules.some(r => r.text === 'Fichier de 3.7\u00a0Go au plus'))
  assert.equal(kindInfo('video', null, [], F).upload?.text, 'Tous les réseaux : Fichier de 1\u00a0Go au plus')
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

const open = {
  post_kinds: {
    video: ['tiktok', 'threads', 'linkedin'], image: ['threads', 'linkedin'], text: ['threads'], carousel: ['threads'],
    document: ['linkedin'], story: [], poll: ['threads'],
  },
} as unknown as Pick<Config, 'post_kinds'>
const cardsOf = (accounts: Account[], hide: boolean, value: Parameters<typeof kindCards>[4] = 'video') =>
  kindCards(open, accounts, offeredKinds(open, accounts), hide, value).map(c => [c.kind, c.off, c.reason?.text ?? null, c.reason?.values ?? null])

test('grille : natures ouvertes par le serveur, quels que soient mes comptes ; fermée partout ([]) : absente', () => {
  assert.deepEqual(gridKinds(open), ['video', 'image', 'text', 'carousel', 'poll', 'document'])
  assert.deepEqual(offeredKinds(open, [account('tiktok', 1)]), ['video'])
})

test('sans LinkedIn, Document grisé avec « Connectez un compte LinkedIn » ; la vidéo jamais grisée', () => {
  assert.deepEqual(cardsOf([account('tiktok', 1)], false), [
    ['video', false, null, null],
    ['image', true, 'Connectez un compte {platforms} ou {last}', { platforms: 'Threads', last: 'LinkedIn' }],
    ['text', true, 'Connectez un compte {platform}', { platform: 'Threads' }],
    ['carousel', true, 'Connectez un compte {platform}', { platform: 'Threads' }],
    ['poll', true, 'Connectez un compte {platform}', { platform: 'Threads' }],
    ['document', true, 'Connectez un compte {platform}', { platform: 'LinkedIn' }],
  ])
  assert.deepEqual(cardsOf([account('linkedin', 2)], false).filter(c => c[1]).map(c => c[0]), ['text', 'carousel', 'poll'])
  assert.deepEqual(cardsOf([account('linkedin', 2, { role: 'viewer' })], false).filter(c => !c[1]).map(c => c[0]), ['video'])
})

test('types indisponibles masqués : retirés de la grille, sauf le type choisi', () => {
  const li = [account('linkedin', 2)]
  assert.deepEqual(cardsOf(li, true).map(c => c[0]), ['video', 'image', 'document'])
  assert.deepEqual(cardsOf(li, true, 'poll').map(c => [c[0], c[1]]), [['video', false], ['image', false], ['poll', true], ['document', false]])
})

test('comptes pas encore chargés : aucune carte grisée ni masquée', () => {
  for (const hide of [false, true]) {
    assert.deepEqual(kindCards(open, [], null, hide, 'video').map(c => [c.kind, c.off, c.reason]), gridKinds(open).map(k => [k, false, null]))
  }
})

test('la fenêtre (i) d’un type grisé dit quels réseaux le reçoivent', () => {
  const info = kindInfo('document', { max_upload_bytes: 1, ...open }, [account('tiktok', 1)], F)
  assert.deepEqual(info.platforms.map(p => p.label), ['LinkedIn'])
  assert.deepEqual(info.accounts.map(a => a.reason), ['Pas de « Document » sur TikTok'])
})
