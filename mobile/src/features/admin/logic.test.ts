import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  GIB, appsOf, badgesOf, choiceOf, countByStatus, curvePoints, effectiveQuota, eraseConfirmed, featureSource, filterStories, gbInput,
  globalDraft, groupByApp, historyLine, knownLimit, lastTotal, memberActions, needsStepUp, parseGb, parseLimit, personalDraft,
  quotaTone, quotaValue, ruleChanges, sizeText, storageTone, storiesActive, usedPercent, usersQuery, withChoice,
} from './logic.ts'
import type { AdminUser, QuotaAccount, QuotaUsage, UserStory } from '../../lib/api-admin'

const story = (id: number, over: Partial<UserStory> = {}): UserStory => ({
  id, title: `Story ${id}`, story: 'En tant que…', details: null, area: null, status: 'idea', priority: 'medium',
  created_at: '2026-12-01T10:00:00Z', updated_at: `2026-12-0${id}T10:00:00Z`, ...over,
})

const user = (over: Partial<AdminUser> = {}): AdminUser => ({
  id: 2, email: 'p@t.dev', name: 'P', avatar_url: null, created_at: '', last_login: null, is_active: true, is_superadmin: false,
  is_staff: false, cm_access: null, access: 'ok', waitlist: false, features: {}, role: 'member', status: 'active', ...over,
})

test('re-vérification demandée : 403 twofa_session_required seulement', () => {
  assert.equal(needsStepUp({ status: 403, message: 'twofa_session_required' }), true)
  assert.equal(needsStepUp({ status: 403, message: 'Réservé aux administrateurs' }), false)
  assert.equal(needsStepUp({ status: 401, message: 'twofa_session_required' }), false)
})

test('stories : filtre par état et texte, priorité haute puis plus récentes', () => {
  const items = [story(1, { priority: 'low' }), story(2), story(3, { priority: 'high', status: 'planned' }), story(4, { title: 'Admin mobile' })]
  assert.deepEqual(filterStories(items, null, '').map(s => s.id), [3, 4, 2, 1])
  assert.deepEqual(filterStories(items, 'planned', '').map(s => s.id), [3])
  assert.deepEqual(filterStories(items, null, 'mobile').map(s => s.id), [4])
  assert.deepEqual(filterStories(items, null, '#2').map(s => s.id), [2])
  const c = countByStatus(items)
  assert.equal(c.idea, 3); assert.equal(c.planned, 1)
  assert.equal(storiesActive({ idea: 2, planned: 1, in_progress: 1, done: 9 }), 4)
})

test('historique : états et priorités en clair', () => {
  assert.deepEqual(historyLine({ kind: 'status', field: 'status', old_value: 'idea', new_value: 'in_progress' }),
    { text: 'État : {avant} → {apres}', vars: { avant: 'Idée', apres: 'En cours' } })
  assert.equal(historyLine({ kind: 'edited', field: 'title', old_value: 'a', new_value: 'b' }).vars.champ, 'titre')
})

test('utilisateurs : actions, badges et exceptions comme le site', () => {
  assert.deepEqual(memberActions(user(), 1), ['waitlist', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ status: 'waitlist' }), 1), ['give', 'block', 'admin'])
  assert.deepEqual(memberActions(user({ id: 1, is_superadmin: true }), 1), [])
  assert.deepEqual(memberActions(user({ owner: true }), 1), [])
  assert.deepEqual(badgesOf(user({ status: 'waitlist', access: 'waitlist' })).map(b => b.label), ['Liste d’attente'])
  const u = withChoice(user({ features: { flags: { on: false, source: 'auto', override: null, note: null } } }), 'flags', 'on')
  assert.equal(choiceOf(u.features.flags), 'on')
  assert.equal(u.features.flags.source, 'user')
})

test('personnes : paramètres de recherche, de filtre, d’app et de tri', () => {
  assert.deepEqual(usersQuery({ q: '  ', filter: 'all', sort: 'joined', app: null }), { q: undefined, filter: 'all', sort: 'joined', app: null })
  assert.deepEqual(usersQuery({ q: ' léo ', filter: 'override', sort: 'name', app: 'clip' }), { q: 'léo', filter: 'override', sort: 'name', app: 'clip' })
})

test('personnes : les quatre apps, ouvertes, refusées ou inconnues', () => {
  const u = user({ features: {
    app_content: { on: true, source: 'auto', override: null, note: null },
    app_clip: { on: false, source: 'user', override: false, note: null },
  } })
  assert.deepEqual(appsOf(u), [
    { app: 'content', on: true }, { app: 'community', on: null }, { app: 'clip', on: false }, { app: 'chain', on: null },
  ])
})

test('fonctionnalités rangées par app, accès en tête, sans app à la fin', () => {
  const g = groupByApp([
    { key: 'flags', app: 'community', kind: 'feature' }, { key: 'x' }, { key: 'clip_relay', app: 'clip', kind: 'feature' },
    { key: 'app_clip', app: 'clip', kind: 'access' }, { key: 'ig', app: 'content', kind: 'feature' },
  ] as { key: string; app?: 'content' | 'community' | 'clip' | 'chain'; kind?: 'access' | 'feature' }[])
  assert.deepEqual(g.map(x => [x.app, x.items.map(f => f.key)]), [
    ['content', ['ig']], ['community', ['flags']], ['clip', ['app_clip', 'clip_relay']], [null, ['x']],
  ])
})

test('profil : source d’une fonctionnalité', () => {
  assert.equal(featureSource({ on: false, source: 'user', auto: '' }).text, 'Exception : désactivée pour cette personne')
  assert.deepEqual(featureSource({ on: false, source: 'auto', auto: 'Admins de CM' }), { text: 'Par défaut : {regle}', vars: { regle: 'Admins de CM' } })
  assert.equal(featureSource({ on: true, source: 'plan', auto: '' }).text, 'Selon le plan')
})

const usage = (over: Partial<QuotaUsage>): QuotaUsage => ({
  kind: 'video', used: 0, used_kind: 0, limit: null, source: null, rule: null, personal: null, ratio: null, ...over,
})

test('quotas : couleur et valeur de la pastille', () => {
  assert.equal(quotaTone(usage({ limit: null, used: 3 })), 'muted')
  assert.equal(quotaTone(usage({ limit: 10, used: 3, ratio: 0.3 })), 'ok')
  assert.equal(quotaTone(usage({ limit: 10, used: 8, ratio: 0.8 })), 'warn')
  assert.equal(quotaTone(usage({ limit: 5, used: 5, ratio: 1 })), 'danger')
  assert.equal(quotaTone(usage({ limit: 0, used: 0 })), 'danger')
  assert.equal(quotaTone(usage({ limit: 10, used: 9 })), 'warn')
  assert.deepEqual(quotaValue(usage({ limit: 0 })), { text: 'bloqué', vars: {} })
  assert.deepEqual(quotaValue(usage({ limit: null, used: 2 })), { text: '{used} · ∞', vars: { used: 2 } })
  assert.deepEqual(quotaValue(usage({ limit: 5, used: 4 })), { text: '{used} / {limit}', vars: { used: 4, limit: 5 } })
  assert.equal(knownLimit({ known_limit: null }), null)
  assert.deepEqual(knownLimit({ known_limit: { max: 50, per: 'space' } }), { text: '{n} envois / 24 h par espace', vars: { n: 50 } })
})

test('quotas : champs « Ma règle » et règles envoyées', () => {
  const acc = (id: number, kinds: QuotaUsage[]) => ({ platform: 'instagram', id, kinds } as QuotaAccount)
  const draft = personalDraft([acc(1, [usage({ kind: 'video', personal: 5 }), usage({ kind: 'story' })]), acc(2, [usage({ kind: 'video', personal: 5 })])])
  assert.deepEqual(draft, { 'instagram:video': '5', 'instagram:story': '' })
  assert.equal(parseLimit(''), null)
  assert.equal(parseLimit(' 12 '), 12)
  assert.equal(parseLimit('-1'), undefined)
  assert.deepEqual(ruleChanges(draft, { 'instagram:video': '', 'instagram:story': '3' }), {
    rules: [{ platform: 'instagram', kind: 'video', max_posts: null }, { platform: 'instagram', kind: 'story', max_posts: 3 }], invalid: [],
  })
  assert.deepEqual(ruleChanges(draft, { 'instagram:video': '5', 'instagram:story': 'abc' }), { rules: [], invalid: ['instagram:story'] })
  const g = globalDraft({
    platforms: [{ platform: 'youtube', label: 'YouTube', kinds: ['video', 'text'], known_limit: null }],
    rules: [{ platform: 'youtube', kind: 'video', max_posts: 5 }, { platform: '*', kind: '*', max_posts: 9 }],
  })
  assert.deepEqual(g, { 'youtube:video': '5', 'youtube:text': '' })
})

test('RGPD : le mot de confirmation', () => {
  assert.equal(eraseConfirmed(' effacer '), true)
  assert.equal(eraseConfirmed('EFFACE'), false)
})

test('stockage : taille lisible et saisie en Go', () => {
  assert.deepEqual(sizeText(0), { text: '{n} Mo', n: 0 })
  assert.deepEqual(sizeText(9.5 * GIB), { text: '{n} Go', n: 9.5 })
  assert.deepEqual(sizeText(2 * 1024 ** 4), { text: '{n} To', n: 2 })
  assert.equal(gbInput(null), '')
  assert.equal(gbInput(0), '')
  assert.equal(gbInput(2.5 * GIB), '2.5')
  assert.equal(parseGb(''), 0)
  assert.equal(parseGb('0'), 0)
  assert.equal(parseGb('2,5'), 2.5 * GIB)
  assert.equal(parseGb('-3'), undefined)
  assert.equal(parseGb('beaucoup'), undefined)
  assert.equal(parseGb('102401'), undefined)
})

test('stockage : couleur, pourcentage, quota effectif', () => {
  assert.equal(storageTone(null), 'muted')
  assert.equal(storageTone(89), 'ok')
  assert.equal(storageTone(90), 'warn')
  assert.equal(storageTone(120), 'danger')
  assert.equal(usedPercent(1, 4), 25)
  assert.equal(usedPercent(1, null), null)
  assert.deepEqual(effectiveQuota(undefined, 5 * GIB), { bytes: 5 * GIB, source: 'default' })
  assert.deepEqual(effectiveQuota({ quota_bytes: 0 }, 5 * GIB), { bytes: null, source: 'exception' })
})

test('stockage : courbe et dernier total', () => {
  const d = (total_bytes: number) => ({ total_bytes })
  assert.deepEqual(curvePoints([], 300, 100), { points: '', max: 0 })
  assert.deepEqual(curvePoints([d(3)], 300, 100), { points: '0,0 300,0', max: 3 })
  assert.deepEqual(curvePoints([d(10), d(0), d(5)], 300, 100), { points: '0,0 150,100 300,50', max: 10 })
  assert.equal(lastTotal({ start_total_bytes: 4, days: [] }), 4)
})
