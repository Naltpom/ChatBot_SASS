import { test } from 'node:test'
import assert from 'node:assert/strict'
import { formatRule, kindPlatforms, kindRules, POST_KIND_ORDER, type KindRule, type RuleFormat } from '../../../core/apps/content/composer/post-kinds.ts'
import { accountOff, gridKinds, kindAccounts, kindCards, kindInfo, offText } from './kind-info-logic.ts'

const F: RuleFormat = { t: (fr, vars) => fr.replaceAll(/\{(\w+)\}/g, (m, k: string) => (vars && k in vars ? String(vars[k]) : m)), num: String }
const text = (rules: readonly KindRule[]) => rules.map(r => formatRule(r, F))
const POST_KINDS = {
  video: ['tiktok', 'youtube', 'instagram', 'threads', 'facebook'],
  image: ['instagram', 'threads', 'facebook'],
  carousel: ['instagram', 'threads'],
}
const acc = (platform: string, patch: Record<string, unknown> = {}) => ({ platform, can_publish: true, mode: 'api', ...patch })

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

test('motif d’un compte grisé : type absent du réseau, ou Instagram géré par la routine', () => {
  assert.equal(offText('kind', 'Carrousel', 'TikTok', F.t), 'Pas de « Carrousel » sur TikTok')
  assert.equal(offText('routine', 'Image', 'Instagram', F.t), 'Reel seulement : compte géré par la routine')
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

test('Vidéo sur YouTube : Short jusqu’à 3 min, vidéo jusqu’à 12 h, 15 min sans chaîne vérifiée, selon le compte', () => {
  const youtube = kindInfo('video', POST_KINDS).platforms.find(p => p.platform === 'youtube')
  assert.ok(youtube)
  assert.deepEqual(text(youtube.rules).slice(0, 3), [
    'Formats : MP4, MOV, WebM',
    'Short jusqu’à 3\u00a0min ; au-delà, vidéo jusqu’à 12\u00a0h (15\u00a0min si la chaîne n’est pas vérifiée)',
    'Fichier de 256\u00a0Go au plus',
  ])
  assert.equal(youtube.rules[1].byAccount, true)
})

test('plafond du serveur : seulement sur la ligne « Tous les réseaux », tailles par réseau du référentiel', () => {
  const small = kindInfo('video', { video: [...POST_KINDS.video, 'linkedin'] }, 500 * 1024 ** 2)
  assert.deepEqual(text(small.upload), ['Fichier de 500\u00a0Mo au plus'])
  for (const p of small.platforms) assert.deepEqual(p.rules, kindRules('video', p.platform), p.platform)
  const sizes = (platform: string) => text(small.platforms.find(p => p.platform === platform)?.rules ?? []).filter(s => s.startsWith('Fichier'))
  assert.deepEqual(sizes('tiktok'), ['Fichier de 3.7\u00a0Go au plus'])
  assert.deepEqual(sizes('instagram'), ['Fichier de 300\u00a0Mo au plus'])
  assert.deepEqual(sizes('linkedin'), ['Fichier de 75\u00a0Ko à 500\u00a0Mo'])
  assert.deepEqual(text(kindInfo('video', POST_KINDS).upload), ['Fichier de 1\u00a0Go au plus'])
  assert.deepEqual(text(kindInfo('video', POST_KINDS, null).upload), ['Fichier de 1\u00a0Go au plus'])
  assert.deepEqual(kindInfo('text', { text: ['threads'] }, 500 * 1024 ** 2).upload, [])
})

test('grille : types dans l’ordre du référentiel, comme dans l’app', () => {
  assert.deepEqual(gridKinds(['video', 'image', 'text', 'carousel', 'story', 'audio', 'document', 'poll', 'long_text', 'thread']),
    ['video', 'image', 'text', 'carousel', 'story', 'audio', 'poll', 'long_text', 'thread', 'document'])
  assert.deepEqual(gridKinds(['document', 'video']), ['video', 'document'])
})

const GRID = ['video', 'image', 'text', 'carousel', 'story', 'document'] as const
const OPEN = { ...POST_KINDS, text: ['threads', 'facebook', 'linkedin'], story: ['instagram', 'facebook'], document: ['linkedin'] }
const cards = (accounts: ReturnType<typeof acc>[] | null, hide = false, value: (typeof GRID)[number] = 'video') =>
  kindCards(GRID, OPEN, accounts, hide, value).map(c => [c.kind, c.off, c.reason ? formatRuleText(c.reason) : null])
const formatRuleText = (r: { text: string; values: Readonly<Record<string, string>> }) => F.t(r.text, r.values)

test('grille : type qu’aucun de mes comptes ne reçoit grisé avec le réseau à connecter ; vidéo jamais grisée', () => {
  assert.deepEqual(cards([acc('tiktok')]), [
    ['video', false, null],
    ['image', true, 'Connectez un compte Instagram, Threads ou Facebook'],
    ['text', true, 'Connectez un compte Threads, Facebook ou LinkedIn'],
    ['carousel', true, 'Connectez un compte Instagram ou Threads'],
    ['story', true, 'Connectez un compte Instagram ou Facebook'],
    ['document', true, 'Connectez un compte LinkedIn'],
  ])
  assert.deepEqual(cards([acc('linkedin')]).filter(c => !c[1]).map(c => c[0]), ['video', 'text', 'document'])
  assert.deepEqual(cards([acc('instagram', { mode: 'routine' })]).find(c => c[0] === 'story'), ['story', true, 'Reel seulement : compte géré par la routine'])
})

test('types indisponibles masqués : retirés, sauf le type choisi', () => {
  assert.deepEqual(cards([acc('linkedin')], true).map(c => c[0]), ['video', 'text', 'document'])
  assert.deepEqual(cards([acc('linkedin')], true, 'story').map(c => [c[0], c[1]]), [['video', false], ['text', false], ['story', true], ['document', false]])
})

test('comptes pas encore chargés : aucune carte grisée ni masquée', () => {
  for (const hide of [false, true]) assert.deepEqual(cards(null, hide).map(c => [c[0], c[1]]), GRID.map(k => [k, false]))
})

test('(i) d’un type grisé : la fenêtre dit quels réseaux le reçoivent', () => {
  assert.deepEqual(kindInfo('document', OPEN).platforms.map(p => p.label), ['LinkedIn'])
})
