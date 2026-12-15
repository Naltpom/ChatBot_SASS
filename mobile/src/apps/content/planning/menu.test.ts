// Menu d'actions des cartes du planning (appui long) et nature des cartes : logique propre à l'app (menu.ts) et
// traductions anglaises de tous les textes du module commun (PLANNING_TEXTS), de « Média supprimé » et du stockage.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'
import { PLANNING_TEXTS, confirmationOf, planningActions, runSteps, stepsOf, withPost } from '../../../core/socle/planning-actions.ts'
import { MEDIA_REMOVED_TEXTS, POST_PREVIEW_TEXTS } from '../../../core/socle/post-preview.ts'
import { STORAGE_TEXTS } from '../../../core/socle/storage.ts'
import { APPLY_OTHERS_TEXTS } from '../../../core/apps/content/composer/apply-others.ts'
import applyOthersEn from '../../../core/apps/content/composer/i18n.en.ts'
import { allVideos, countKey, execWith, hasMore, MENU_ICON, MENU_UI_TEXTS, retryAll, retryBlocked, retryTargets, rightsOf, rowBadge, rowKind, rowMenu, rowRemoved } from './menu.ts'

// Dictionnaire anglais lu comme scripts/i18n-check.mjs (clés des fichiers lib/i18n/en/*.ts et du dictionnaire commun).
const dictDir = new URL('../../../lib/i18n/en/', import.meta.url).pathname
const EN_KEYS = new Set<string>()
for (const f of readdirSync(dictDir)) {
  const s = readFileSync(join(dictDir, f), 'utf8')
  for (const m of s.matchAll(/^\s*(['"`])((?:\\.|(?!\1).)*)\1\s*:/gm)) EN_KEYS.add(m[2].replaceAll(/\\(['"`\\])/g, '$1'))
}
for (const k of Object.keys(applyOthersEn)) EN_KEYS.add(k)
const fr = (k: string, v?: Record<string, string | number>) => k.replaceAll(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m))

const target = (id: number, platform: string, status: string, extra: Record<string, unknown> = {}) =>
  ({ kind: 'target' as const, id, platform, account_id: 1, account_name: 'A', status, post_id: 7, group: 'p7', at: '2026-12-01T10:00:00Z', title: 'T', ...extra })

test('textes du module commun et de l’interface : tous traduits en anglais', () => {
  const missing = [...PLANNING_TEXTS, ...MENU_UI_TEXTS, ...APPLY_OTHERS_TEXTS].filter(k => !EN_KEYS.has(k))
  assert.deepEqual(missing, [])
})

test('textes de l’aperçu et du téléchargement d’une publication : tous traduits en anglais', () => {
  assert.deepEqual(POST_PREVIEW_TEXTS.filter(k => !EN_KEYS.has(k)), [])
})

test('textes de « Média supprimé » et du stockage Chapote : tous traduits en anglais', () => {
  assert.deepEqual([...MEDIA_REMOVED_TEXTS, ...STORAGE_TEXTS].filter(k => !EN_KEYS.has(k)), [])
})

test('exec : chaque étape appelle la bonne fonction d’API', async () => {
  const calls: string[] = []
  const api = {
    cancelTarget: async (id: number) => { calls.push(`cancel ${id}`) },
    publishNow: async (id: number) => { calls.push(`now ${id}`) },
    publishedByHand: async (id: number) => { calls.push(`hand ${id}`) },
    deletePost: async (id: number) => { calls.push(`delete ${id}`) },
    removePublished: async (id: number) => { calls.push(`removePublished ${id}`) },
    removeVideo: async (id: number) => { calls.push(`removeVideo ${id}`) },
    holdPost: async (id: number, only?: readonly number[]) => { calls.push(`hold ${id} ${(only || []).join(',')}`) },
  }
  const exec = execWith(api)
  await exec({ op: 'cancel', id: 1 })
  await exec({ op: 'publishNow', id: 2 })
  await exec({ op: 'publishedByHand', id: 3 })
  await exec({ op: 'deletePost', id: 4 })
  await exec({ op: 'removePublished', id: 5 })
  await exec({ op: 'removeVideo', id: 6 })
  await exec({ op: 'hold', id: 7, targets: [8, 9] })
  assert.deepEqual(calls, ['cancel 1', 'now 2', 'hand 3', 'delete 4', 'removePublished 5', 'removeVideo 6', 'hold 7 8,9'])

  // Retirer une publication relue, rien de publié : annule chaque cible puis supprime la publication.
  calls.length = 0
  const rights = rightsOf(true, [])
  const { subject } = rowMenu({ key: 'p7', items: [target(11, 'tiktok', 'SCHEDULED'), target(12, 'threads', 'FAILED')] }, rights)
  const fresh = withPost(subject, { id: 7, kind: 'image', targets: [target(11, 'tiktok', 'SCHEDULED'), target(12, 'threads', 'FAILED')] })
  const remove = planningActions(fresh, rights).find(a => a.id === 'remove')
  assert.ok(remove)
  const r = await runSteps(stepsOf(remove, fresh.postId), exec)
  assert.equal(r.error, null)
  assert.deepEqual(calls, ['cancel 11', 'cancel 12', 'delete 7'])
})

test('droits : compte en lecture seule exclu, rôle « viewer » → seulement Ouvrir (pas de menu)', () => {
  const g = { key: 'p7', items: [target(11, 'tiktok', 'SCHEDULED'), target(12, 'threads', 'SCHEDULED', { account_id: 2 })] }
  const accounts = [{ platform: 'threads' as const, id: 2, role: 'viewer' as const }]
  const { actions } = rowMenu(g, rightsOf(true, accounts))
  assert.deepEqual(actions.map(a => a.id), ['open', 'publishNow', 'markPublished', 'hold', 'remove'])
  assert.deepEqual(actions.find(a => a.id === 'publishNow')?.platforms, ['tiktok'])
  assert.equal(hasMore(actions), true)

  const viewer = rowMenu(g, rightsOf(false, accounts)).actions
  assert.deepEqual(viewer.map(a => a.id), ['open'])
  assert.equal(hasMore(viewer), false)
  // Carte qui ne s'ouvre pas et rien à faire : aucun menu.
  assert.deepEqual(rowMenu(g, rightsOf(false, []), false).actions, [])
  for (const a of actions) assert.ok(MENU_ICON[a.id])
})

test('confirmation Threads image : la phrase nomme la nature et les plateformes', () => {
  const rights = rightsOf(true, [])
  // Les deux cibles sur la carte : les actions ne portent que sur les cibles de la carte (withPost).
  const { subject } = rowMenu({ key: 'p7', items: [target(12, 'threads', 'SCHEDULED'), target(13, 'facebook', 'SCHEDULED')] }, rights)
  const fresh = withPost(subject, { id: 7, kind: 'image', targets: [target(12, 'threads', 'SCHEDULED'), target(13, 'facebook', 'SCHEDULED')] })
  const a = planningActions(fresh, rights).find(x => x.id === 'publishNow')
  assert.ok(a)
  const c = confirmationOf(a, fresh, fr)
  assert.ok(c)
  assert.equal(c.message, 'L’image part tout de suite sur Threads et Facebook. Impossible de l’annuler ensuite.')
})

test('nature d’une carte : marque image / texte / carrousel, rien pour une vidéo ; compte « vidéos » ou « publications »', () => {
  const video = { key: 'p1', items: [target(1, 'tiktok', 'SCHEDULED', { post_kind: 'video' })] }
  const old = { key: 'p2', items: [target(2, 'tiktok', 'SCHEDULED')] }            // serveur plus ancien : pas de post_kind
  const image = { key: 'p3', items: [target(3, 'threads', 'SCHEDULED', { post_kind: 'image' })] }
  const carousel = { key: 'p4', items: [target(4, 'threads', 'SCHEDULED', { post_kind: 'carousel', item_count: 3 })] }
  const text = { key: 'p5', items: [target(5, 'facebook', 'PUBLISHED', { post_kind: 'text' })] }
  assert.equal(rowBadge(video), null)
  assert.equal(rowBadge(old), null)
  assert.equal(rowKind(old), null)
  assert.deepEqual(rowBadge(image), { key: 'Image', n: null })
  assert.deepEqual(rowBadge(carousel), { key: 'Carrousel · {n} éléments', n: 3 })
  assert.deepEqual(rowBadge(text), { key: 'Texte', n: null })
  assert.equal(allVideos([video, old]), true)
  assert.equal(allVideos([video, text]), false)
  assert.equal(countKey(1, true), '{n} vidéo')
  assert.equal(countKey(2, true), '{n} vidéos')
  assert.equal(countKey(1, false), '{n} publication')
  assert.equal(countKey(3, false), '{n} publications')
  for (const k of [countKey(1, true), countKey(2, true), countKey(1, false), countKey(2, false)]) assert.ok(MENU_UI_TEXTS.includes(k))
})

test('cible podcast en échec : « Relancer » (can_retry du serveur, compte modifiable)', async () => {
  const pod = target(21, 'podcast', 'FAILED', { can_retry: true, account_id: 4 })
  const g = { key: 'p7', items: [target(20, 'tiktok', 'PUBLISHED'), pod, target(22, 'threads', 'FAILED', { can_retry: false })] }
  assert.deepEqual(retryTargets(g, rightsOf(true, [])).map(x => x.id), [21])
  assert.deepEqual(retryTargets(g, rightsOf(true, [{ platform: 'podcast', id: 4, role: 'viewer' }])), [])
  assert.deepEqual(retryTargets(g, rightsOf(false, [])), [])
  assert.deepEqual(retryTargets({ key: 'p7', items: [target(21, 'podcast', 'SCHEDULED', { can_retry: true })] }, rightsOf(true, [])), [])
  const calls: number[] = []
  assert.deepEqual(await retryAll(retryTargets(g, rightsOf(true, [])), async id => { calls.push(id) }), { done: ['podcast'], error: null })
  assert.deepEqual(calls, [21])
  const failed = await retryAll([{ id: 1, platform: 'podcast' }, { id: 2, platform: 'tiktok' }], async () => { throw new Error('Déjà relancée.') })
  assert.deepEqual(failed, { done: [], error: 'Déjà relancée.' })
})

test('média supprimé : « Publier maintenant » grisé avec son motif, « Relancer » seulement grisé', async () => {
  const removed = { media_removed: { at: '2026-12-01T10:00:00Z', reason: 'rotation' } }
  const g = { key: 'p7', items: [target(11, 'tiktok', 'SCHEDULED', removed), target(12, 'threads', 'FAILED', { can_retry: true, ...removed })] }
  const rights = rightsOf(true, [])
  const { actions } = rowMenu(g, rights)
  const now = actions.find(a => a.id === 'publishNow')
  assert.equal(now?.disabled, 'Média supprimé : redéposez la vidéo pour la réutiliser.')
  const image = { key: 'p9', items: [target(15, 'tiktok', 'SCHEDULED', { post_kind: 'image', ...removed })] }
  assert.equal(rowMenu(image, rights).actions.find(a => a.id === 'publishNow')?.disabled, 'Média supprimé : recréez la publication pour la réutiliser.')
  assert.deepEqual(retryTargets(g, rights), [])
  assert.deepEqual(retryBlocked(g, rights).map(x => x.id), [12])
  assert.deepEqual(retryBlocked(g, rightsOf(false, [])), [])
  // Fichier présent : rien de grisé, « Relancer » normal.
  const ok = { key: 'p8', items: [target(13, 'tiktok', 'SCHEDULED'), target(14, 'threads', 'FAILED', { can_retry: true, media_removed: null })] }
  assert.equal(rowMenu(ok, rights).actions.find(a => a.id === 'publishNow')?.disabled, undefined)
  assert.deepEqual(retryTargets(ok, rights).map(x => x.id), [14])
  assert.deepEqual(retryBlocked(ok, rights), [])
  // Marque de la carte du planning.
  assert.equal(rowRemoved(g), 'Média supprimé')
  assert.equal(rowRemoved(ok), null)
})
