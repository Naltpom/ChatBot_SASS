// Menu d'actions des cartes du planning (appui long) et nature des cartes : logique propre à l'app (menu.ts) et
// traductions anglaises de ses textes d'interface (ceux du module commun, PLANNING_TEXTS : core/i18n-en.test.ts).
// Étapes et leurs appels (execWith), droits (rightsOf), hasMoreThanOpen et kindBadge : testés dans le module commun
// (shared/cm-core/planning-actions.test.ts).
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { test } from 'node:test'
import { projectKeys } from '../../core/i18n-check.ts'
import { confirmationOf, hasMoreThanOpen, planningActions, rightsOf, withPost } from '../../core/planning-actions.ts'
import { allVideos, countKey, MENU_ICON, MENU_UI_TEXTS, rowKind, rowMenu } from './menu.ts'

// Dictionnaire anglais lu comme scripts/i18n-check.mjs : src/i18n/en/*.ts plus le dictionnaire commun
// (core/i18n-en*.ts), même règle de fichiers et même lecture des clés (core/i18n-check.ts).
const EN_KEYS = projectKeys({ list: d => readdirSync(d), read: f => readFileSync(f, 'utf8') },
  new URL('../../i18n/en/', import.meta.url).pathname, new URL('../../core/', import.meta.url).pathname)
const fr = (k: string, v?: Record<string, string | number | null | undefined>) => k.replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m))

const target = (id: number, platform: string, status: string, extra: Record<string, unknown> = {}) =>
  ({ kind: 'target' as const, id, platform, account_id: 1, account_name: 'A', status, post_id: 7, group: 'p7', at: '2026-12-01T10:00:00Z', title: 'T', ...extra })

test('textes de l’interface du menu : tous traduits en anglais', () => {
  const missing = MENU_UI_TEXTS.filter(k => !EN_KEYS.has(k))
  assert.deepEqual(missing, [])
})

test('droits : compte en lecture seule exclu, rôle « viewer » → seulement Ouvrir (pas de menu)', () => {
  const g = { key: 'p7', items: [target(11, 'tiktok', 'SCHEDULED'), target(12, 'threads', 'SCHEDULED', { account_id: 2 })] }
  const accounts = [{ platform: 'threads' as const, id: 2, role: 'viewer' as const }]
  // Comme PlanMenu.tsx : rôle lu dans les comptes de la session.
  const roleOf = (p: string, id: number) => accounts.find(a => a.platform === p && a.id === id)?.role
  const { actions } = rowMenu(g, rightsOf(true, roleOf))
  assert.deepEqual(actions.map(a => a.id), ['open', 'publishNow', 'markPublished', 'hold', 'remove'])
  assert.deepEqual(actions.find(a => a.id === 'publishNow')!.platforms, ['tiktok'])
  assert.equal(hasMoreThanOpen(actions), true)

  const viewer = rowMenu(g, rightsOf(false, roleOf)).actions
  assert.deepEqual(viewer.map(a => a.id), ['open'])
  assert.equal(hasMoreThanOpen(viewer), false)
  // Carte qui ne s'ouvre pas et rien à faire : aucun menu.
  assert.deepEqual(rowMenu(g, rightsOf(false, () => null), false).actions, [])
  for (const a of actions) assert.ok(MENU_ICON[a.id])
})

test('confirmation Threads image : la phrase nomme la nature et les plateformes', () => {
  const rights = rightsOf(true, () => null)
  // Les deux cibles sur la carte : les actions ne portent que sur les cibles de la carte (withPost).
  const { subject } = rowMenu({ key: 'p7', items: [target(12, 'threads', 'SCHEDULED'), target(13, 'facebook', 'SCHEDULED')] }, rights)
  const fresh = withPost(subject, { id: 7, kind: 'image', targets: [target(12, 'threads', 'SCHEDULED'), target(13, 'facebook', 'SCHEDULED')] })
  const a = planningActions(fresh, rights).find(x => x.id === 'publishNow')!
  const c = confirmationOf(a, fresh, fr)!
  assert.equal(c.message, 'L’image part tout de suite sur Threads et Facebook. Impossible de l’annuler ensuite.')
})

test('nature d’une carte : inconnue sur un serveur plus ancien ; compte « vidéos » ou « publications »', () => {
  const video = { key: 'p1', items: [target(1, 'tiktok', 'SCHEDULED', { post_kind: 'video' })] }
  const old = { key: 'p2', items: [target(2, 'tiktok', 'SCHEDULED')] }            // serveur plus ancien : pas de post_kind
  const text = { key: 'p5', items: [target(5, 'facebook', 'PUBLISHED', { post_kind: 'text' })] }
  assert.equal(rowKind(old), null)
  assert.deepEqual(rowKind(text), { kind: 'text', itemCount: null })
  assert.equal(allVideos([video, old]), true)
  assert.equal(allVideos([video, text]), false)
  assert.equal(countKey(1, true), '{n} vidéo')
  assert.equal(countKey(2, true), '{n} vidéos')
  assert.equal(countKey(1, false), '{n} publication')
  assert.equal(countKey(3, false), '{n} publications')
  for (const k of [countKey(1, true), countKey(2, true), countKey(1, false), countKey(2, false)]) assert.ok(MENU_UI_TEXTS.includes(k))
})
