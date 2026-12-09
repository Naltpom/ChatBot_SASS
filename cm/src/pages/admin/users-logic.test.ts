import { test } from 'node:test'
import assert from 'node:assert/strict'
import type { AdminFeature, AdminUser } from '../../api/admin'
import {
  GIB, accessKeyOf, appsOf, backOf, choiceOf, curvePoints, effectiveQuota, enabledOf, featureDescription, featureLabel, gbInput,
  globalChoiceOf, globalDraft, lastTotal, memberActions, monthlyRows, parseGb, parseLimit, parseQuotasQuery, parseUsersQuery,
  personalDraft, quotaSourceText, quotaText, quotaTone, quotasQueryString, roleOf, rulesDiff, sizeText, sourceText, statusOf,
  storageTone, usedPercent, usersQueryString,
} from './users-logic.ts'

const feat = (o: Partial<AdminFeature> = {}): AdminFeature => ({
  key: 'flags', label: 'Étiquettes', description: '', auto: '', default: null, users_on: 0, users_off: 0, ...o,
})
const user = (o: Partial<AdminUser> = {}): AdminUser => ({
  id: 1, email: 'a@b.c', name: 'A', avatar_url: null, created_at: '2026-01-01T00:00:00Z', last_login: null, is_active: true,
  is_superadmin: false, is_staff: false, cm_access: null, access: 'ok', waitlist: false,
  features: { flags: { on: false, source: 'auto', override: null, note: null } }, ...o,
})

test('choix et valeur envoyée', () => {
  assert.equal(choiceOf({ override: null }), 'default')
  assert.equal(choiceOf({ override: true }), 'on')
  assert.equal(choiceOf({ override: false }), 'off')
  assert.equal(choiceOf(undefined), 'default')
  assert.equal(enabledOf('default'), null)
  assert.equal(enabledOf('auto'), null)
  assert.equal(enabledOf('on'), true)
  assert.equal(enabledOf('off'), false)
  assert.equal(globalChoiceOf({ default: null }), 'auto')
  assert.equal(globalChoiceOf({ default: false }), 'off')
})

test('rôle et adhésion', () => {
  assert.equal(roleOf(user()), 'member')
  assert.equal(roleOf(user({ is_superadmin: true, role: 'admin' })), 'admin')
  assert.equal(roleOf(user({ owner: true })), 'admin')
  assert.equal(roleOf(user({ role: 'service' })), 'service')
  assert.equal(statusOf(user({ status: 'blocked' })), 'blocked')
  assert.equal(statusOf(user({ status: null, access: 'waitlist' })), null)
  // API plus ancienne (sans `status`) : déduit de l'accès.
  assert.equal(statusOf(user({ access: 'waitlist' })), 'waitlist')
  assert.equal(statusOf(user({ cm_access: 'beta' })), 'active')
  assert.equal(statusOf(user()), null)
})

test('actions de la fiche', () => {
  assert.deepEqual(memberActions(user({ owner: true, is_superadmin: true, status: 'active' }), 2), [])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'active' }), 2), ['waitlist', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'waitlist' }), 2), ['give', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ role: 'member', status: 'blocked' }), 2), ['give', 'waitlist', 'admin'])
  assert.deepEqual(memberActions(user({ is_superadmin: true, role: 'admin', status: 'active' }), 2), ['waitlist', 'block', 'unadmin'])
  // Soi-même : rien qui retire son accès ou son rôle d'admin.
  assert.deepEqual(memberActions(user({ id: 2, is_superadmin: true, role: 'admin', status: 'active' }), 2), [])
  assert.deepEqual(memberActions(user({ id: 2, role: 'service', status: 'waitlist' }), 2), ['give'])
})

test('libellé et description dans la langue, repli sur le français puis sur la clé', () => {
  const brick = feat({ key: 'brick.content.post.publish', label: 'Publier', label_en: 'Publish', description: 'publier', description_en: 'publish' })
  assert.equal(featureLabel(brick, 'en'), 'Publish')
  assert.equal(featureLabel(brick, 'fr'), 'Publier')
  assert.equal(featureDescription(brick, 'en'), 'publish')
  assert.equal(featureLabel(feat({ label_en: null }), 'en'), 'Étiquettes')
  assert.equal(featureDescription(feat({ description: 'trier' }), 'en'), 'trier')
  assert.equal(featureLabel(feat({ key: 'brick.x.y.z', label: '' }), 'fr'), 'brick.x.y.z')
})

test('apps d’une personne : clé d’accès du registre, repli sur app_<app>', () => {
  const reg = [feat({ key: 'app_content', app: 'content', kind: 'access' }), feat({ key: 'open_chain', app: 'chain', kind: 'access' })]
  assert.equal(accessKeyOf('chain', reg), 'open_chain')
  assert.equal(accessKeyOf('clip', reg), 'app_clip')
  const on = { on: true, source: 'auto' as const, override: null, note: null }
  const u = user({ features: { app_content: on, open_chain: { ...on, on: false }, app_clip: on } })
  assert.deepEqual(appsOf(u, reg), [
    { app: 'content', on: true }, { app: 'community', on: false }, { app: 'clip', on: true }, { app: 'chain', on: false },
  ])
})

test('filtres et tri de la liste gardés dans l’adresse', () => {
  assert.deepEqual(parseUsersQuery(new URLSearchParams('q=léo&filter=waitlist&app=clip&sort=name')),
    { q: 'léo', filter: 'waitlist', app: 'clip', sort: 'name' })
  assert.deepEqual(parseUsersQuery(new URLSearchParams('filter=x&app=y&sort=z')), { q: '', filter: 'all', app: null, sort: 'joined' })
  assert.equal(usersQueryString({ q: ' a ', filter: 'all', app: null, sort: 'joined' }), '?q=a')
  assert.equal(usersQueryString({ q: '', filter: 'override', app: 'chain', sort: 'seen' }), '?filter=override&app=chain&sort=seen')
  assert.equal(usersQueryString({}), '')
  const back = usersQueryString(parseUsersQuery(new URLSearchParams('sort=name&app=content')))
  assert.deepEqual(parseUsersQuery(new URLSearchParams(back)), { q: '', filter: 'all', app: 'content', sort: 'name' })
  assert.deepEqual(parseQuotasQuery(new URLSearchParams('platform=youtube&near=1')), { q: '', platform: 'youtube', near: true, personal: false })
  assert.equal(quotasQueryString({ platform: null, near: false, personal: true, q: '' }), '?personal=1')
})

test('retour du profil : une page de l’administration seulement', () => {
  assert.equal(backOf({ back: '/admin/utilisateurs?sort=name' }), '/admin/utilisateurs?sort=name')
  assert.equal(backOf({ back: '/admin/quotas?near=1' }), '/admin/quotas?near=1')
  assert.equal(backOf({ back: 'https://ailleurs.example' }), '/admin/utilisateurs')
  assert.equal(backOf(null), '/admin/utilisateurs')
})

test('source d’un réglage', () => {
  const f = { source: 'user' as const, override: true, on: true, auto: 'Tout le monde' }
  assert.deepEqual(sourceText(f), ['Exception : activée pour cette personne'])
  assert.deepEqual(sourceText({ ...f, override: false, on: false }), ['Exception : désactivée pour cette personne'])
  assert.deepEqual(sourceText({ ...f, source: 'default', override: null, on: false }), ['Réglage global : désactivée pour tous'])
  assert.deepEqual(sourceText({ ...f, source: 'auto', override: null }), ['Par défaut : {rule}', { rule: 'Tout le monde' }])
})

test('couleur et texte d’une pastille de quota', () => {
  assert.equal(quotaTone({ used: 3, limit: null }), 'muted')
  assert.equal(quotaTone({ used: 0, limit: 0 }), 'danger')
  assert.equal(quotaTone({ used: 5, limit: 5 }), 'danger')
  assert.equal(quotaTone({ used: 4, limit: 5 }), 'warn')
  assert.equal(quotaTone({ used: 7, limit: 10 }), 'ok')
  assert.deepEqual(quotaText({ used: 2, limit: null }), ['{used} · ∞', { used: 2 }])
  assert.deepEqual(quotaText({ used: 0, limit: 0 }), ['bloqué', {}])
  assert.deepEqual(quotaText({ used: 4, limit: 5 }), ['{used} / {limit}', { used: 4, limit: 5 }])
  assert.equal(quotaSourceText({ source: null, rule: null }), 'aucune règle')
  assert.equal(quotaSourceText({ source: 'global', rule: { platform: '*', kind: 'video' } }), 'règle globale commune')
  assert.equal(quotaSourceText({ source: 'personal', rule: { platform: 'youtube', kind: 'video' } }), 'règle personnelle')
})

test('règles de quota : champs, valeurs et changements seulement', () => {
  const k = (kind: string, personal: number | null) => ({ kind, used: 0, used_kind: 0, limit: null, source: null, rule: null, personal, ratio: null })
  const draft = personalDraft([{ platform: 'youtube', kinds: [k('video', 5), k('text', null)] }, { platform: 'youtube', kinds: [k('video', 5)] }])
  assert.deepEqual(draft, { 'youtube:video': '5', 'youtube:text': '' })
  assert.deepEqual(globalDraft([{ platform: 'instagram', kind: 'story', max_posts: 5 }, { platform: '*', kind: 'video', max_posts: 9 }]),
    { 'instagram:story': '5' })
  assert.equal(parseLimit(''), null)
  assert.equal(parseLimit(' 12 '), 12)
  assert.equal(parseLimit('-1'), undefined)
  assert.equal(parseLimit('2.5'), undefined)
  assert.deepEqual(rulesDiff(draft, { ...draft, 'youtube:video': '', 'youtube:text': '0' }), [
    { platform: 'youtube', kind: 'video', max_posts: null }, { platform: 'youtube', kind: 'text', max_posts: 0 },
  ])
  assert.deepEqual(rulesDiff(draft, draft), [])
  assert.equal(rulesDiff(draft, { ...draft, 'youtube:text': 'abc' }), null)
})

test('stockage : taille lisible en unités binaires', () => {
  assert.deepEqual(sizeText(0), { text: '{n} Mo', n: 0 })
  assert.deepEqual(sizeText(null), { text: '{n} Mo', n: 0 })
  assert.deepEqual(sizeText(300 * 1024 ** 2), { text: '{n} Go', n: 0.3 })
  assert.deepEqual(sizeText(50 * 1024 ** 2), { text: '{n} Mo', n: 50 })
  assert.deepEqual(sizeText(9.5 * GIB), { text: '{n} Go', n: 9.5 })
  assert.deepEqual(sizeText(1.5 * 1024 ** 4), { text: '{n} To', n: 1.5 })
})

test('stockage : saisie en Go', () => {
  assert.equal(gbInput(null), '')
  assert.equal(gbInput(0), '')
  assert.equal(gbInput(10 * GIB), '10')
  assert.equal(gbInput(2.5 * GIB), '2.5')
  assert.equal(parseGb(''), 0)
  assert.equal(parseGb('  '), 0)
  assert.equal(parseGb('0'), 0)
  assert.equal(parseGb('10'), 10 * GIB)
  assert.equal(parseGb('2,5'), 2.5 * GIB)
  assert.equal(parseGb('2.5'), 2.5 * GIB)
  assert.equal(parseGb('-1'), undefined)
  assert.equal(parseGb('dix'), undefined)
  assert.equal(parseGb('1e3'), undefined)
  // 100 To au plus, comme l'API.
  assert.equal(parseGb('102400'), 102400 * GIB)
  assert.equal(parseGb('102401'), undefined)
})

test('stockage : couleur, pourcentage et quota effectif', () => {
  assert.equal(storageTone(null), 'muted')
  assert.equal(storageTone(50), 'ok')
  assert.equal(storageTone(90), 'warn')
  assert.equal(storageTone(100), 'danger')
  assert.equal(usedPercent(5, 10), 50)
  assert.equal(usedPercent(5, null), null)
  assert.equal(usedPercent(5, 0), null)
  assert.deepEqual(effectiveQuota(null, 10 * GIB), { bytes: 10 * GIB, source: 'default' })
  assert.deepEqual(effectiveQuota(null, null), { bytes: null, source: 'default' })
  assert.deepEqual(effectiveQuota({ quota_bytes: 0 }, 10 * GIB), { bytes: null, source: 'exception' })
  assert.deepEqual(effectiveQuota({ quota_bytes: 2 * GIB }, null), { bytes: 2 * GIB, source: 'exception' })
})

test('stockage : points de la courbe et dernier total', () => {
  const d = (total_bytes: number) => ({ total_bytes })
  assert.deepEqual(curvePoints([], 100, 50), { points: '', max: 0 })
  assert.deepEqual(curvePoints([d(4)], 100, 50), { points: '0,0 100,0', max: 4 })
  assert.deepEqual(curvePoints([d(0), d(0)], 100, 50), { points: '0,50 100,50', max: 0 })
  assert.deepEqual(curvePoints([d(0), d(5), d(10)], 100, 50), { points: '0,50 50,25 100,0', max: 10 })
  assert.equal(lastTotal({ start_total_bytes: 7, days: [] }), 7)
  assert.equal(lastTotal({ start_total_bytes: 7, days: [{ day: '2026-12-01', added_bytes: 3, removed_bytes: 0, net_bytes: 3, total_bytes: 10 }] }), 10)
})

test('stockage : dépôts par mois, le plus récent d’abord', () => {
  const m = (month: string, media_type: 'video' | 'image', bytes: number) => ({ month, media_type, bytes, persons: 1, average_bytes: bytes })
  const rows = monthlyRows([m('2026-11', 'video', 5), m('2026-12', 'image', 2), m('2026-11', 'image', 1)])
  assert.deepEqual(rows.map(r => r.month), ['2026-12', '2026-11'])
  assert.equal(rows[1].byType.video?.bytes, 5)
  assert.equal(rows[1].byType.image?.bytes, 1)
  assert.equal(rows[0].byType.video, undefined)
})
